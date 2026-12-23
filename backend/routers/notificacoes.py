import logging
import threading
import time
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from auth import UsuarioAutenticado, get_current_user
from supabase_client import get_supabase
from utils import contas_pagar_dados as dados_contas_pagar
from utils.paginacao import em_lotes

logger = logging.getLogger(__name__)

router = APIRouter(dependencies=[Depends(get_current_user)])

# ---------------------------------------------------------------------------
# Geração de lembretes fora do caminho da request
#
# O GET /notificacoes/ é consultado pelo frontend a cada minuto. Antes, os
# geradores rodavam em TODA chamada e faziam uma consulta de existência por
# combinação (programação x usuário), multiplicando o tráfego ao Supabase.
# Agora rodam no máximo 1x/hora por processo e resolvem a existência em UMA
# consulta por lote.
# ---------------------------------------------------------------------------
_INTERVALO_GERACAO_SEGUNDOS = 3600
_ultima_geracao = 0.0
_trava_geracao = threading.Lock()


def resetar_geracao_lembretes() -> None:
    """Zera o relógio da geração de lembretes (usado nos testes)."""
    global _ultima_geracao
    _ultima_geracao = 0.0


def _executar_geradores_se_necessario(db) -> None:
    """Executa os geradores no máximo 1x/hora (sem bloquear requests simultâneas)."""
    global _ultima_geracao
    agora = time.monotonic()
    if agora - _ultima_geracao < _INTERVALO_GERACAO_SEGUNDOS:
        return
    if not _trava_geracao.acquire(blocking=False):
        return  # outra request já está gerando
    try:
        if time.monotonic() - _ultima_geracao < _INTERVALO_GERACAO_SEGUNDOS:
            return
        _gerar_lembretes_ferias(db)
        _gerar_lembretes_documentos_veiculos(db)
        _gerar_lembretes_contas_pagar(db)
        _ultima_geracao = time.monotonic()
    finally:
        _trava_geracao.release()


class NotificacaoCreate(BaseModel):
    tipo: str = Field("ferias", description="Tipo da notificação (ex: ferias)")
    titulo: str = Field(..., min_length=1, description="Título curto da notificação")
    mensagem: str = Field(..., min_length=1, description="Descrição da notificação")
    destinatario: str | None = Field(None, description="E-mail do usuário destinatário")
    ferias_id: int | None = Field(None, description="ID do registro de férias relacionado")
    veiculo_documento_id: int | None = Field(None, description="ID do documento de veículo relacionado")
    criada_por: str | None = Field(None, description="Usuário que originou a notificação")


class NotificacaoResponse(BaseModel):
    id: int
    tipo: str
    titulo: str
    mensagem: str
    destinatario: str | None
    ferias_id: int | None = None
    veiculo_documento_id: int | None = None
    lida: bool
    criada_por: str | None
    created_at: str | None = None


def _gerar_lembretes_ferias(db) -> None:
    """Gera lembretes para programações de férias ainda não confirmadas.

    Para cada registro com status "Programado", cria uma notificação 30 dias
    antes da data de início e, a partir daí, uma nova notificação a cada 3 dias
    até a data de início. A geração é idempotente: verifica se já existe uma
    notificação com o mesmo destinatário, registro e mensagem.
    """
    try:
        programacoes = db.table("gestao_ferias").select("id, nome, data_inicio").eq("status", "Programado").execute()
        if not programacoes.data:
            return

        destinatarios = db.table("usuarios").select("email, permissoes").eq("ativo", True).execute()
        alvos = [u["email"] for u in destinatarios.data if "ferias" in (u.get("permissoes") or [])]
        if not alvos:
            return

        hoje = datetime.now().date()
        pendentes = []  # (ferias_id, titulo, mensagem)

        for p in programacoes.data:
            try:
                inicio = datetime.strptime(p["data_inicio"], "%Y-%m-%d").date()
            except Exception:
                continue

            if inicio < hoje:
                continue

            nome = p["nome"]
            ferias_id = p["id"]
            inicio_br = inicio.strftime("%d/%m/%Y")

            # Datas de lembrete: 30 dias antes do início e depois a cada 3 dias até o início
            datas_lembrete = []
            d = inicio - timedelta(days=30)
            while d <= inicio:
                datas_lembrete.append(d)
                d = d + timedelta(days=3)

            # Gera APENAS o lembrete do passo atual (maior data de lembrete já chegada),
            # evitando gerar todos os atrasados de uma só vez
            passo_atual = [dia for dia in datas_lembrete if dia <= hoje]
            if not passo_atual:
                continue
            dia = max(passo_atual)

            dias_restantes = (inicio - dia).days
            if dias_restantes == 0:
                titulo = f"Férias de {nome} começam hoje"
                mensagem = f"As férias de {nome} começam hoje ({inicio_br}) e a programação ainda não foi confirmada."
            else:
                titulo = f"Férias de {nome} em {dias_restantes} dias"
                mensagem = (
                    f"Faltam {dias_restantes} dias para o início das férias de "
                    f"{nome} ({inicio_br}). A programação ainda não foi confirmada."
                )
            pendentes.append((ferias_id, titulo, mensagem))

        if not pendentes:
            return

        # Existentes em UMA consulta por lote (antes: 1 SELECT por programação x usuário)
        existentes = set()
        for lote_ids in em_lotes(sorted({p[0] for p in pendentes})):
            for lote_alvos in em_lotes(alvos):
                resp = (
                    db.table("notificacoes")
                    .select("ferias_id, destinatario, mensagem")
                    .eq("tipo", "ferias")
                    .in_("ferias_id", lote_ids)
                    .in_("destinatario", lote_alvos)
                    .execute()
                )
                for n in resp.data or []:
                    existentes.add((n.get("ferias_id"), n.get("destinatario"), n.get("mensagem")))

        for ferias_id, titulo, mensagem in pendentes:
            for alvo in alvos:
                if (ferias_id, alvo, mensagem) in existentes:
                    continue
                db.table("notificacoes").insert(
                    {
                        "tipo": "ferias",
                        "titulo": titulo,
                        "mensagem": mensagem,
                        "destinatario": alvo,
                        "ferias_id": ferias_id,
                        "criada_por": "Sistema",
                    },
                    returning="minimal",
                ).execute()
    except Exception as e:
        logger.warning(f"Erro ao gerar lembretes de férias: {e}")


def _gerar_lembretes_documentos_veiculos(db) -> None:
    """Gera lembretes de vencimento dos documentos dos veículos (aba Documentos).

    Para cada documento de veículo com data de validade, cria notificações para
    os usuários com permissão 'manutencao':
      - lembretes a cada 3 dias começando 30 dias antes do vencimento (mensagem
        com os dias restantes), acompanhando o mesmo padrão das férias;
      - 1 notificação de "Vencido" após a data (mensagem fixa, idempotente).

    A geração é idempotente: verifica se já existe uma notificação com o mesmo
    documento (veiculo_documento_id), destinatário, tipo e mensagem.
    """
    try:
        docs = (
            db.table("veiculo_documentos")
            .select("id, tipo, data_validade, veiculo_id")
            .not_.is_("data_validade", None)
            .execute()
        )
        if not docs.data:
            return

        veiculos = {v["id"]: v for v in db.table("veiculos").select("id, modelo, placa").execute().data}

        destinatarios = db.table("usuarios").select("email, permissoes").eq("ativo", True).execute()
        alvos = [u["email"] for u in destinatarios.data if "manutencao" in (u.get("permissoes") or [])]
        if not alvos:
            return

        hoje = datetime.now().date()
        pendentes = []  # (veiculo_documento_id, titulo, mensagem)

        for d in docs.data:
            try:
                validade = datetime.strptime(d["data_validade"], "%Y-%m-%d").date()
            except Exception:
                continue

            veiculo = veiculos.get(d["veiculo_id"], {})
            rotulo = f"{veiculo.get('modelo', '')} - {veiculo.get('placa', '')}".strip()
            if not rotulo:
                rotulo = f"Veículo #{d['veiculo_id']}"
            validade_br = validade.strftime("%d/%m/%Y")
            doc_id = d["id"]

            if validade < hoje:
                titulo = f"Documento vencido: {d['tipo']}"
                mensagem = f'O documento "{d["tipo"]}" do veículo {rotulo} venceu em {validade_br} e está vencido.'
            else:
                dias_total = (validade - hoje).days
                if dias_total > 30:
                    continue
                # Passos de lembrete: 30 dias antes e depois a cada 3 dias até a data
                datas_lembrete = []
                passo = validade - timedelta(days=30)
                while passo <= validade:
                    datas_lembrete.append(passo)
                    passo = passo + timedelta(days=3)
                passo_atual = [dia for dia in datas_lembrete if dia <= hoje]
                if not passo_atual:
                    continue
                dia = max(passo_atual)
                dias_restantes = (validade - dia).days
                if dias_restantes == 0:
                    titulo = f"Documento vence hoje: {d['tipo']}"
                    mensagem = f'O documento "{d["tipo"]}" do veículo {rotulo} vence hoje ({validade_br}).'
                else:
                    titulo = f"Documento vence em {dias_restantes} dias"
                    mensagem = (
                        f'O documento "{d["tipo"]}" do veículo {rotulo} '
                        f"vence em {dias_restantes} dia(s) ({validade_br})."
                    )
            pendentes.append((doc_id, titulo, mensagem))

        if not pendentes:
            return

        # Existentes em UMA consulta por lote (antes: 1 SELECT por documento x usuário)
        existentes = set()
        for lote_ids in em_lotes(sorted({p[0] for p in pendentes})):
            for lote_alvos in em_lotes(alvos):
                resp = (
                    db.table("notificacoes")
                    .select("veiculo_documento_id, destinatario, mensagem")
                    .eq("tipo", "documento_veiculo")
                    .in_("veiculo_documento_id", lote_ids)
                    .in_("destinatario", lote_alvos)
                    .execute()
                )
                for n in resp.data or []:
                    existentes.add(
                        (n.get("veiculo_documento_id"), n.get("destinatario"), n.get("mensagem"))
                    )

        for doc_id, titulo, mensagem in pendentes:
            for alvo in alvos:
                if (doc_id, alvo, mensagem) in existentes:
                    continue
                db.table("notificacoes").insert(
                    {
                        "tipo": "documento_veiculo",
                        "titulo": titulo,
                        "mensagem": mensagem,
                        "destinatario": alvo,
                        "veiculo_documento_id": doc_id,
                        "criada_por": "Sistema",
                    },
                    returning="minimal",
                ).execute()
    except Exception as e:
        logger.warning(f"Erro ao gerar lembretes de documentos de veículos: {e}")


def _brl_contas_pagar(valor) -> str:
    texto = f"{float(valor or 0):,.2f}"
    return "R$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _gerar_lembretes_contas_pagar(db) -> None:
    try:
        destinatarios = db.table("usuarios").select("email, permissoes").eq("ativo", True).execute()
        alvos = [u["email"] for u in (destinatarios.data or []) if "contas_pagar" in (u.get("permissoes") or [])]
        if not alvos:
            return
        hoje = dados_contas_pagar.hoje_brasil()
        titulos = dados_contas_pagar.carregar_titulos(db, ativo=True, hoje=hoje)
        abertas = dados_contas_pagar.parcelas_abertas(titulos, hoje)
        vencidas = [r for r in abertas if r["dias_atraso"] > 0]
        proximas = [r for r in abertas if r["dias_atraso"] == 0 and 0 <= r["dias_para_vencer"] <= 7]
        if not vencidas and not proximas:
            return
        total_vencido = dados_contas_pagar.somar_moeda(vencidas, "saldo")
        total_proximo = dados_contas_pagar.somar_moeda(proximas, "saldo")
        data_ref = hoje.strftime("%d/%m/%Y")
        titulo = "Contas a Pagar — vencimentos"
        mensagem = (
            f"Em {data_ref}: {len(vencidas)} parcela(s) vencida(s) ({_brl_contas_pagar(total_vencido)}) e "
            f"{len(proximas)} parcela(s) vencendo nos próximos 7 dias ({_brl_contas_pagar(total_proximo)})."
        )
        existentes = (
            db.table("notificacoes")
            .select("destinatario, mensagem")
            .eq("tipo", "contas_pagar")
            .execute()
        )
        existentes_set = {(n.get("destinatario"), n.get("mensagem")) for n in (existentes.data or [])}
        for alvo in alvos:
            if (alvo, mensagem) in existentes_set:
                continue
            db.table("notificacoes").insert(
                {
                    "tipo": "contas_pagar",
                    "titulo": titulo,
                    "mensagem": mensagem,
                    "destinatario": alvo,
                    "lida": False,
                    "criada_por": "Sistema",
                    "created_at": dados_contas_pagar.agora_fuso_brasil().isoformat(),
                }
            ).execute()
    except Exception as e:
        logger.warning(f"Erro ao gerar lembretes de contas a pagar: {e}")


@router.get("/", response_model=list[NotificacaoResponse])
def listar_notificacoes(
    lida: bool | None = Query(None, description="Filtra por lida/não lida"),
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    """Lista apenas as notificações do usuário autenticado (e-mail derivado do token)."""
    try:
        _executar_geradores_se_necessario(db)
        query = (
            db.table("notificacoes")
            .select(
                "id, tipo, titulo, mensagem, destinatario, ferias_id, "
                "veiculo_documento_id, lida, criada_por, created_at"
            )
            .order("created_at", desc=True)
            .limit(100)
        )

        # Escopo obrigatório: ignora qualquer destinatário enviado pelo cliente
        query = query.eq("destinatario", usuario.email)
        if lida is not None:
            # `not is true` também captura registros com lida NULL (legado),
            # que o `eq(false)` deixaria de fora
            query = query.eq("lida", True) if lida else query.not_.is_("lida", True)

        response = query.execute()
        # Normaliza lida NULL (registros legados) para False, evitando erro de
        # serialização no response_model (lida é bool) e mantendo-os como "não lidas"
        for n in response.data:
            if n.get("lida") is None:
                n["lida"] = False
        return response.data
    except Exception:
        logger.exception("Erro ao listar notificações")
        raise HTTPException(status_code=500, detail="Erro ao listar notificações") from None


@router.post("/", response_model=NotificacaoResponse, status_code=201)
def criar_notificacao(
    notificacao: NotificacaoCreate, usuario: UsuarioAutenticado = Depends(get_current_user), db=Depends(get_supabase)
):
    """Cria uma notificação para o próprio usuário autenticado (destinatário vem do token)."""
    try:
        payload = notificacao.model_dump()
        payload["destinatario"] = usuario.email
        payload["lida"] = False
        response = db.table("notificacoes").insert(payload).execute()
        if not response.data:
            raise HTTPException(status_code=500, detail="Falha ao criar notificação.")
        return response.data[0]
    except Exception:
        logger.exception("Erro ao criar notificação")
        raise HTTPException(status_code=500, detail="Erro ao criar notificação") from None


@router.patch("/{notificacao_id}/lida")
def marcar_lida(notificacao_id: int, usuario: UsuarioAutenticado = Depends(get_current_user), db=Depends(get_supabase)):
    """Marca uma notificação do usuário autenticado como lida."""
    try:
        response = (
            db.table("notificacoes")
            .update({"lida": True})
            .eq("id", notificacao_id)
            .eq("destinatario", usuario.email)
            .execute()
        )
        if not response.data:
            raise HTTPException(status_code=404, detail="Notificação não encontrada.")
        return {"success": True, "id": notificacao_id}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao marcar notificação como lida")
        raise HTTPException(status_code=500, detail="Erro ao marcar notificação como lida") from None


@router.delete("/{notificacao_id}")
def excluir_notificacao(
    notificacao_id: int, usuario: UsuarioAutenticado = Depends(get_current_user), db=Depends(get_supabase)
):
    """Exclui uma notificação do usuário autenticado."""
    try:
        response = (
            db.table("notificacoes").delete().eq("id", notificacao_id).eq("destinatario", usuario.email).execute()
        )
        if not response.data:
            raise HTTPException(status_code=404, detail="Notificação não encontrada.")
        return {"success": True, "id": notificacao_id}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao excluir notificação")
        raise HTTPException(status_code=500, detail="Erro ao excluir notificação") from None


@router.post("/marcar-todas-lidas")
def marcar_todas_lidas(usuario: UsuarioAutenticado = Depends(get_current_user), db=Depends(get_supabase)):
    """Marca todas as notificações do usuário autenticado como lidas."""
    try:
        # Sem filtro em lida: garante que registros com lida NULL (legado)
        # também sejam marcados. returning="minimal": o PostgREST não devolve
        # todas as linhas alteradas (economia de tráfego).
        db.table("notificacoes").update({"lida": True}, returning="minimal").eq(
            "destinatario", usuario.email
        ).execute()
        return {"success": True}
    except Exception:
        logger.exception("Erro ao marcar notificações como lidas")
        raise HTTPException(status_code=500, detail="Erro ao marcar notificações como lidas") from None
