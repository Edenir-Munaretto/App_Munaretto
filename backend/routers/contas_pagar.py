import calendar
import io
import logging
import math
import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import BaseModel, Field, field_validator

from auth import UsuarioAutenticado, get_current_user, require_permisao
from supabase_client import get_supabase
from utils import contas_pagar_dados as dados
from utils.date_helpers import agora_fuso_brasil
from utils.documentos_financeiros import (
    CATEGORIAS_CONTAS_PAGAR,
    FORMAS_PAGAMENTO,
    TIPOS_DOCUMENTO,
    normalizar_categoria_contas_pagar,
    normalizar_documento,
    normalizar_texto,
    normalizar_tipo_documento,
    somente_digitos,
)
from utils.moeda import formatar_moeda_br
from utils.paginacao import em_lotes, ler_paginado
from utils.pdf_contas_pagar import gerar_pdf_relatorio
from utils.relatorios_contas_pagar import ParametroRelatorioError, construir_relatorio
from utils.xlsx_contas_pagar import gerar_xlsx_relatorio

router = APIRouter(dependencies=[Depends(require_permisao("contas_pagar"))])

logger = logging.getLogger(__name__)

MAX_IMPORT_SIZE = 10 * 1024 * 1024
STATUS_LISTAGEM = {"Aberto", "Parcial", "Pago", "Vencido", "Cancelado", "Em aberto"}

TipoRelatorio = Literal[
    "posicao_aberta",
    "contas_a_vencer",
    "contas_vencidas",
    "previsao_saidas",
    "contas_pagas",
    "por_fornecedor",
    "resumo_periodo",
    "recorrencias",
    "auditoria",
]


def _agora_iso() -> str:
    return agora_fuso_brasil().isoformat()


def _limpar(valor) -> str | None:
    if valor is None:
        return None
    texto = str(valor).strip()
    return texto or None


def _dec(valor) -> Decimal:
    try:
        numero = Decimal(str(valor))
    except Exception:
        raise HTTPException(status_code=400, detail="Valor numérico inválido.") from None
    if not numero.is_finite():
        raise HTTPException(status_code=400, detail="Valor numérico inválido.")
    return dados.arredondar(numero)


def _validar_data_iso(valor, campo: str) -> date:
    texto = str(valor or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
        raise HTTPException(status_code=400, detail=f"{campo} inválida. Use o formato AAAA-MM-DD.")
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{campo} inválida. Use o formato AAAA-MM-DD.") from None


def _validar_mes(valor: str | None) -> str:
    hoje = dados.hoje_brasil()
    texto = (valor or hoje.strftime("%Y-%m")).strip()
    if not re.fullmatch(r"\d{4}-\d{2}", texto):
        raise HTTPException(status_code=400, detail="Mês inválido. Use o formato AAAA-MM.")
    ano, mes = int(texto[:4]), int(texto[5:])
    if ano < 1900 or not 1 <= mes <= 12:
        raise HTTPException(status_code=400, detail="Mês inválido. Use o formato AAAA-MM.")
    return texto


def _validar_forma_pagamento(valor) -> str | None:
    texto = _limpar(valor)
    if not texto:
        return None
    chave = texto.lower()
    if chave not in FORMAS_PAGAMENTO:
        raise HTTPException(
            status_code=400,
            detail=f"Forma de pagamento inválida. Valores válidos: {', '.join(FORMAS_PAGAMENTO)}.",
        )
    return chave


def _validar_tipo_documento(valor) -> str:
    tipo = normalizar_tipo_documento(valor)
    if not tipo:
        raise HTTPException(
            status_code=400,
            detail=f"Tipo de documento inválido. Valores válidos: {', '.join(TIPOS_DOCUMENTO)}.",
        )
    return tipo


def _validar_categoria(valor, legado_permitido: str | None = None) -> str | None:
    texto = _limpar(valor)
    if not texto:
        return None
    categoria = normalizar_categoria_contas_pagar(texto)
    if categoria:
        return categoria
    if legado_permitido and normalizar_texto(texto) == normalizar_texto(legado_permitido):
        return _limpar(legado_permitido)
    raise HTTPException(
        status_code=400,
        detail=f"Categoria inválida. Valores válidos: {', '.join(CATEGORIAS_CONTAS_PAGAR)}.",
    )


def _resolver_tipo_documento_baixa(valor, titulo: dict | None = None, atual: str | None = None) -> str:
    """Tipo de documento da baixa: informado → baixa atual → título (legado) → Diversas."""
    if _limpar(valor):
        return _validar_tipo_documento(valor)
    if _limpar(atual):
        return _validar_tipo_documento(atual)
    tipo_titulo = _limpar((titulo or {}).get("tipo_documento"))
    if tipo_titulo:
        return _validar_tipo_documento(tipo_titulo)
    return "Diversas"


class FornecedorPayload(BaseModel):
    nome: str = Field(..., min_length=1)
    cpf_cnpj: str | None = None
    telefone: str | None = None
    email: str | None = None
    observacao: str | None = None

    @field_validator("nome")
    @classmethod
    def _nome_obrigatorio(cls, valor: str) -> str:
        texto = str(valor or "").strip()
        if len(texto) < 2:
            raise ValueError("Informe o nome do fornecedor.")
        return texto

    @field_validator("cpf_cnpj", "telefone", "email", "observacao")
    @classmethod
    def _campos_vazios(cls, valor):
        if isinstance(valor, str):
            texto = valor.strip()
            return texto or None
        return valor


class ParcelaInput(BaseModel):
    numero: int | None = None
    data_vencimento: str
    valor: float


class ContaCreate(BaseModel):
    fornecedor_id: int | None = None
    fornecedor_nome: str | None = None
    cnpj: str | None = None
    tipo_documento: str | None = None
    numero_nf: str | None = None
    data_emissao: str | None = None
    descricao: str | None = None
    categoria: str | None = None
    valor_total: float
    desconto: float = 0
    data_vencimento: str | None = None
    parcelas: list[ParcelaInput] | None = None


class ContaUpdate(BaseModel):
    fornecedor_id: int | None = None
    fornecedor_nome: str | None = None
    cnpj: str | None = None
    tipo_documento: str | None = None
    numero_nf: str | None = None
    data_emissao: str | None = None
    descricao: str | None = None
    categoria: str | None = None
    valor_total: float | None = None
    desconto: float | None = None
    data_vencimento: str | None = None
    parcelas: list[ParcelaInput] | None = None


class CancelamentoPayload(BaseModel):
    motivo: str | None = None
    excluir_manutencoes: bool = False


class BaixaCreate(BaseModel):
    parcela_id: int
    data_pagamento: str
    valor_pago: float
    juros: float = 0
    multa: float = 0
    desconto: float = 0
    forma_pagamento: str | None = None
    tipo_documento: str | None = None
    observacao: str | None = None
    idempotency_key: str | None = None


class BaixaUpdate(BaseModel):
    data_pagamento: str
    valor_pago: float
    juros: float = 0
    multa: float = 0
    desconto: float = 0
    forma_pagamento: str | None = None
    tipo_documento: str | None = None
    observacao: str | None = None


class LoteItem(BaseModel):
    parcela_id: int
    valor_pago: float
    juros: float = 0
    multa: float = 0
    desconto: float = 0


class BaixaMassaCreate(BaseModel):
    idempotency_key: str
    data_pagamento: str
    forma_pagamento: str | None = None
    tipo_documento: str | None = None
    observacao: str | None = None
    itens: list[LoteItem]


class RecorrenciaPayload(BaseModel):
    fornecedor_id: int | None = None
    tipo_documento: str
    descricao: str = Field(..., min_length=1)
    categoria: str | None = None
    valor: float = 0
    dia_vencimento: int

    @field_validator("descricao")
    @classmethod
    def _descricao_obrigatoria(cls, valor: str) -> str:
        texto = str(valor or "").strip()
        if not texto:
            raise ValueError("Informe a descrição da recorrência.")
        return texto

    @field_validator("categoria")
    @classmethod
    def _categoria(cls, valor):
        if isinstance(valor, str):
            return valor.strip() or None
        return valor


def _fornecedor_ou_404(db, fornecedor_id: int) -> dict:
    resp = db.table("fornecedores").select("*").eq("id", fornecedor_id).limit(1).execute()
    if not resp.data:
        raise HTTPException(status_code=404, detail="Fornecedor não encontrado.")
    return resp.data[0]


def _fornecedor_duplicado(db, cnpj: str | None, ignorar_id: int | None = None) -> dict | None:
    documento = normalizar_documento(cnpj)
    if not documento:
        return None
    for fornecedor in dados.carregar_fornecedores(db):
        if ignorar_id is not None and fornecedor.get("id") == ignorar_id:
            continue
        if normalizar_documento(fornecedor.get("cpf_cnpj")) == documento:
            return fornecedor
    return None


def _resolver_fornecedor_snapshot(db, fornecedor_id: int | None, fornecedor_nome=None, cnpj=None) -> tuple:
    if fornecedor_id is not None:
        fornecedor = _fornecedor_ou_404(db, fornecedor_id)
        return fornecedor.get("id"), fornecedor.get("nome"), fornecedor.get("cpf_cnpj")
    return None, _limpar(fornecedor_nome), _limpar(cnpj)


@router.get("/fornecedores/")
def listar_fornecedores(
    busca: str | None = Query(None, description="Busca por nome ou CNPJ"),
    incluir_inativos: bool = Query(False),
    db=Depends(get_supabase),
):
    try:
        fornecedores = dados.carregar_fornecedores(db)
        itens = [f for f in fornecedores if incluir_inativos or f.get("ativo", True) is not False]
        if busca:
            termo = normalizar_texto(busca)
            digitos = somente_digitos(busca)
            itens = [
                f
                for f in itens
                if termo in normalizar_texto(f.get("nome"))
                or (digitos and digitos in somente_digitos(f.get("cpf_cnpj")))
                or termo in normalizar_texto(f.get("cpf_cnpj"))
            ]
        itens.sort(key=lambda f: (normalizar_texto(f.get("nome")), f.get("id") or 0))
        return itens
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao listar fornecedores")
        raise HTTPException(status_code=500, detail="Erro ao listar fornecedores") from None


@router.get("/fornecedores/{fornecedor_id}")
def buscar_fornecedor(fornecedor_id: int, db=Depends(get_supabase)):
    try:
        return _fornecedor_ou_404(db, fornecedor_id)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao buscar fornecedor")
        raise HTTPException(status_code=500, detail="Erro ao buscar fornecedor") from None


@router.post("/fornecedores/", status_code=201)
def criar_fornecedor(payload: FornecedorPayload, db=Depends(get_supabase)):
    try:
        if _fornecedor_duplicado(db, payload.cpf_cnpj):
            raise HTTPException(status_code=400, detail="Este CPF/CNPJ já está cadastrado para outro fornecedor.")
        agora = _agora_iso()
        registro = payload.model_dump()
        registro.update({"ativo": True, "created_at": agora, "updated_at": agora})
        resp = db.table("fornecedores").insert(registro).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao criar fornecedor.")
        return resp.data[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao criar fornecedor")
        raise HTTPException(status_code=500, detail="Erro ao criar fornecedor") from None


@router.put("/fornecedores/{fornecedor_id}")
def atualizar_fornecedor(fornecedor_id: int, payload: FornecedorPayload, db=Depends(get_supabase)):
    try:
        _fornecedor_ou_404(db, fornecedor_id)
        if _fornecedor_duplicado(db, payload.cpf_cnpj, ignorar_id=fornecedor_id):
            raise HTTPException(status_code=400, detail="Este CPF/CNPJ já está cadastrado para outro fornecedor.")
        registro = payload.model_dump()
        registro["updated_at"] = _agora_iso()
        resp = db.table("fornecedores").update(registro).eq("id", fornecedor_id).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao atualizar fornecedor.")
        return resp.data[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao atualizar fornecedor")
        raise HTTPException(status_code=500, detail="Erro ao atualizar fornecedor") from None


@router.delete("/fornecedores/{fornecedor_id}")
def excluir_fornecedor(fornecedor_id: int, db=Depends(get_supabase)):
    try:
        _fornecedor_ou_404(db, fornecedor_id)
        db.table("fornecedores").update({"ativo": False, "updated_at": _agora_iso()}).eq("id", fornecedor_id).execute()
        return {"success": True, "message": "Fornecedor excluído com sucesso."}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao excluir fornecedor")
        raise HTTPException(status_code=500, detail="Erro ao excluir fornecedor") from None


def _validar_parcelas(
    parcelas: list[ParcelaInput] | list[dict], valor_total: Decimal, desconto: Decimal, data_vencimento_fallback=None
):
    if valor_total <= 0:
        raise HTTPException(status_code=400, detail="O valor total deve ser maior que zero.")
    if desconto < 0:
        raise HTTPException(status_code=400, detail="O desconto não pode ser negativo.")
    liquido = dados.arredondar(valor_total - desconto)
    if liquido <= 0:
        raise HTTPException(status_code=400, detail="O valor total menos o desconto deve ser maior que zero.")
    itens = []
    if parcelas:
        for indice, parcela in enumerate(parcelas, start=1):
            if isinstance(parcela, dict):
                data_venc = parcela.get("data_vencimento")
                valor = parcela.get("valor")
            else:
                data_venc = parcela.data_vencimento
                valor = parcela.valor
            venc = _validar_data_iso(data_venc, f"Data de vencimento da parcela {indice}")
            valor_dec = _dec(valor)
            if valor_dec <= 0:
                raise HTTPException(status_code=400, detail=f"O valor da parcela {indice} deve ser maior que zero.")
            itens.append({"numero": indice, "data_vencimento": venc.isoformat(), "valor": float(valor_dec)})
    else:
        if not data_vencimento_fallback:
            raise HTTPException(status_code=400, detail="Informe ao menos uma parcela ou a data de vencimento.")
        venc = _validar_data_iso(data_vencimento_fallback, "Data de vencimento")
        itens.append({"numero": 1, "data_vencimento": venc.isoformat(), "valor": float(liquido)})
    soma = sum((dados.decimal_valor(item["valor"]) for item in itens), Decimal("0"))
    if abs(dados.arredondar(soma) - liquido) > Decimal("0.01"):
        raise HTTPException(
            status_code=400,
            detail=(
                f"A soma das parcelas ({dados.arredondar(soma)}) deve fechar com "
                f"valor total menos desconto ({liquido})."
            ),
        )
    return itens


def _inserir_titulo_com_parcelas(db, campos: dict, parcelas: list[dict]) -> dict:
    agora = _agora_iso()
    base = dict(campos)
    base.update({"ativo": True, "created_at": agora, "updated_at": agora})
    titulo = None
    codigo = None
    for tentativa in range(10):
        codigo = dados.gerar_proximo_codigo(db)
        try:
            resp = db.table("contas_pagar").insert({**base, "codigo": codigo}).execute()
        except Exception as exc:
            if dados.eh_violacao_unique(exc) and tentativa < 9:
                logger.warning("Código %s colidiu; tentando novamente.", codigo)
                continue
            raise
        if resp.data:
            titulo = resp.data[0]
            break
    if titulo is None:
        raise HTTPException(status_code=500, detail="Falha ao gerar código do título.")
    inseridas = []
    try:
        for parcela in parcelas:
            resp_parcela = db.table("contas_pagar_parcelas").insert({**parcela, "conta_id": titulo["id"]}).execute()
            if resp_parcela.data:
                inseridas.extend(resp_parcela.data)
    except Exception:
        for parcela in inseridas:
            db.table("contas_pagar_parcelas").delete().eq("id", parcela.get("id")).execute()
        db.table("contas_pagar").delete().eq("id", titulo["id"]).execute()
        raise
    return titulo


def _historiar(db, conta_id: int, acao: str, detalhes: str | None, usuario_email: str | None) -> None:
    try:
        db.table("contas_pagar_historico").insert(
            {
                "conta_id": conta_id,
                "acao": acao,
                "detalhes": detalhes,
                "usuario": usuario_email,
                "created_at": _agora_iso(),
            }
        ).execute()
    except Exception:
        logger.warning("Falha ao registrar histórico do título %s", conta_id)


def _conta_raw_ou_404(db, conta_id: int) -> dict:
    resp = db.table("contas_pagar").select("*").eq("id", conta_id).limit(1).execute()
    if not resp.data:
        raise HTTPException(status_code=404, detail="Título não encontrado.")
    return resp.data[0]


def _tem_baixas(db, conta_id: int) -> bool:
    resp = db.table("contas_pagar_baixas").select("id").eq("conta_id", conta_id).limit(1).execute()
    return bool(resp.data)


@router.get("/resumo")
def resumo_contas_pagar(
    status: str | None = Query(None),
    em_atraso: bool | None = Query(None),
    fornecedor_id: int | None = Query(None),
    categoria: str | None = Query(None),
    tipo_documento: str | None = Query(None),
    vencimento_de: str | None = Query(None),
    vencimento_ate: str | None = Query(None),
    busca: str | None = Query(None),
    db=Depends(get_supabase),
):
    try:
        titulos = _titulos_listagem(
            db,
            status=status,
            em_atraso=em_atraso,
            fornecedor_id=fornecedor_id,
            categoria=categoria,
            tipo_documento=tipo_documento,
            vencimento_de=vencimento_de,
            vencimento_ate=vencimento_ate,
            busca=busca,
        )
        hoje = dados.hoje_brasil()
        abertas = dados.parcelas_abertas(titulos, hoje)
        vence_hoje = [r for r in abertas if r["dias_atraso"] == 0 and r["dias_para_vencer"] == 0]
        proximos_7 = [r for r in abertas if 0 < r["dias_para_vencer"] <= 7]
        atrasadas = [r for r in abertas if r["dias_atraso"] > 0]
        inicio_mes = date(hoje.year, hoje.month, 1)
        ultimo_dia = calendar.monthrange(hoje.year, hoje.month)[1]
        fim_mes = date(hoje.year, hoje.month, ultimo_dia)
        baixas_mes = [
            r
            for r in dados.baixas_detalhadas(titulos)
            if r["data_pagamento"] and inicio_mes <= r["data_pagamento"] <= fim_mes
        ]

        def _card(linhas, campo="saldo"):
            return {"valor": float(dados.somar_moeda(linhas, campo)), "quantidade": len(linhas)}

        pago = _card(baixas_mes, "desembolso")
        pago.update(
            {
                "principal": float(dados.somar_moeda(baixas_mes, "valor_pago")),
                "juros": float(dados.somar_moeda(baixas_mes, "juros")),
                "multa": float(dados.somar_moeda(baixas_mes, "multa")),
            }
        )
        return {
            "vence_hoje": _card(vence_hoje),
            "proximos_7_dias": _card(proximos_7),
            "atrasados": _card(atrasadas),
            "pago_no_mes": pago,
            "total_aberto": _card(abertas),
            "atualizado_em": _agora_iso(),
        }
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao calcular resumo de contas a pagar")
        raise HTTPException(status_code=500, detail="Erro ao calcular resumo de contas a pagar") from None


@router.get("/categorias")
def listar_categorias():
    return list(CATEGORIAS_CONTAS_PAGAR)


def _titulos_listagem(
    db,
    *,
    status: str | None = None,
    em_atraso: bool | None = None,
    fornecedor_id: int | None = None,
    categoria: str | None = None,
    tipo_documento: str | None = None,
    vencimento_de: str | None = None,
    vencimento_ate: str | None = None,
    busca: str | None = None,
) -> list[dict]:
    status_final = None
    if status and str(status).strip():
        texto_status = str(status).strip()
        mapa = {s.casefold(): s for s in STATUS_LISTAGEM}
        status_final = mapa.get(texto_status.casefold())
        if status_final is None:
            raise HTTPException(
                status_code=400,
                detail=f"Status inválido. Valores permitidos: {', '.join(sorted(STATUS_LISTAGEM))}.",
            )
    if tipo_documento:
        tipo_documento = _validar_tipo_documento(tipo_documento)
    de = dados.parse_data(vencimento_de) if vencimento_de else None
    ate = dados.parse_data(vencimento_ate) if vencimento_ate else None
    if vencimento_de and de is None:
        raise HTTPException(status_code=400, detail="Data de vencimento inicial inválida. Use AAAA-MM-DD.")
    if vencimento_ate and ate is None:
        raise HTTPException(status_code=400, detail="Data de vencimento final inválida. Use AAAA-MM-DD.")
    if de and ate and ate < de:
        raise HTTPException(status_code=400, detail="A data final não pode ser anterior à data inicial.")
    ativo = status_final != "Cancelado"
    titulos = dados.carregar_titulos(
        db,
        ativo=ativo,
        fornecedor_id=fornecedor_id,
        categoria=categoria,
        tipo_documento=tipo_documento,
        busca=busca,
        vencimento_de=de,
        vencimento_ate=ate,
    )
    if status_final == "Em aberto":
        titulos = [t for t in titulos if t.get("saldo", 0) > 0 and t.get("status") != "Cancelado"]
    elif status_final:
        titulos = [t for t in titulos if t.get("status") == status_final]
    if em_atraso is not None:
        titulos = [t for t in titulos if bool(t.get("em_atraso")) == em_atraso]
    return titulos


@router.get("/")
def listar_contas_pagar(
    response: Response,
    status: str | None = Query(None),
    em_atraso: bool | None = Query(None),
    fornecedor_id: int | None = Query(None),
    categoria: str | None = Query(None),
    tipo_documento: str | None = Query(None),
    vencimento_de: str | None = Query(None),
    vencimento_ate: str | None = Query(None),
    busca: str | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db=Depends(get_supabase),
):
    try:
        titulos = _titulos_listagem(
            db,
            status=status,
            em_atraso=em_atraso,
            fornecedor_id=fornecedor_id,
            categoria=categoria,
            tipo_documento=tipo_documento,
            vencimento_de=vencimento_de,
            vencimento_ate=vencimento_ate,
            busca=busca,
        )
        total = len(titulos)
        response.headers["X-Total-Count"] = str(total)
        return titulos[offset : offset + limit]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao listar contas a pagar")
        raise HTTPException(status_code=500, detail="Erro ao listar contas a pagar") from None


@router.get("/relatorios/{tipo}")
def emitir_relatorio_contas_pagar(
    tipo: TipoRelatorio,
    formato: Literal["pdf", "xlsx"] = Query("pdf"),
    fornecedor_id: int | None = Query(None),
    categoria: list[str] | None = Query(None),
    tipo_documento: str | None = Query(None),
    forma_pagamento: str | None = Query(None),
    vencimento_de: str | None = Query(None),
    vencimento_ate: str | None = Query(None),
    pagamento_de: str | None = Query(None),
    pagamento_ate: str | None = Query(None),
    data_de: str | None = Query(None),
    data_ate: str | None = Query(None),
    agrupar_por: str | None = Query(None),
    agrupamento: str | None = Query(None),
    incluir_vencidas: bool = Query(False),
    mes: str | None = Query(None),
    acao: str | None = Query(None),
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    try:
        params = {
            "fornecedor_id": fornecedor_id,
            "categoria": categoria,
            "tipo_documento": tipo_documento,
            "forma_pagamento": forma_pagamento,
            "vencimento_de": vencimento_de,
            "vencimento_ate": vencimento_ate,
            "pagamento_de": pagamento_de,
            "pagamento_ate": pagamento_ate,
            "data_de": data_de,
            "data_ate": data_ate,
            "agrupar_por": agrupar_por,
            "agrupamento": agrupamento,
            "incluir_vencidas": incluir_vencidas,
            "mes": mes,
            "acao": acao,
        }
        payload = construir_relatorio(tipo, db, params, usuario.email)
        data_arquivo = dados.hoje_brasil().strftime("%Y%m%d")
        nome_base = f"contas_pagar_{tipo}_{data_arquivo}"
        if formato == "pdf":
            caminho = gerar_pdf_relatorio(payload)
            return FileResponse(caminho, media_type="application/pdf", filename=f"{nome_base}.pdf")
        conteudo = gerar_xlsx_relatorio(payload)
        return Response(
            content=conteudo,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{nome_base}.xlsx"'},
        )
    except ParametroRelatorioError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao gerar relatório de contas a pagar (%s)", tipo)
        raise HTTPException(status_code=500, detail="Erro ao gerar relatório de contas a pagar") from None


@router.get("/modelo")
def baixar_modelo_importacao():
    try:
        wb = Workbook()
        ws = wb.active
        ws.title = "Modelo"
        colunas = [
            "Fornecedor",
            "CNPJ",
            "Tipo do Documento",
            "Número NF",
            "Data de Emissão",
            "Descrição",
            "Categoria",
            "Valor Total",
            "Desconto",
            "Data de Vencimento",
            "Parcelas",
        ]
        fonte = Font(bold=True, color="FFFFFF")
        fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        borda = Border(*[Side(style="thin", color="CBD5E1")] * 4)
        for col, rotulo in enumerate(colunas, start=1):
            celula = ws.cell(row=1, column=col, value=rotulo)
            celula.font = fonte
            celula.fill = fill
            celula.alignment = Alignment(horizontal="center", vertical="center")
            celula.border = borda
        exemplos = [
            {
                "Fornecedor": "Fornecedor Exemplo Ltda",
                "CNPJ": "12.345.678/0001-90",
                "Tipo do Documento": "Nota Fiscal",
                "Número NF": "1234",
                "Data de Emissão": "01/10/2026",
                "Descrição": "Material elétrico",
                "Categoria": "MATERIAL OBRAS",
                "Valor Total": "3000,00",
                "Desconto": "0,00",
                "Data de Vencimento": "01/11/2026",
                "Parcelas": 3,
            },
            {
                "Fornecedor": "Concessionária de Energia",
                "CNPJ": "00.000.000/0001-00",
                "Tipo do Documento": "Boleto",
                "Número NF": "",
                "Data de Emissão": "",
                "Descrição": "Conta de energia",
                "Categoria": "OUTROS",
                "Valor Total": "850,00",
                "Desconto": "",
                "Data de Vencimento": "15/11/2026",
                "Parcelas": 1,
            },
        ]
        for linha_idx, exemplo in enumerate(exemplos, start=2):
            for col, rotulo in enumerate(colunas, start=1):
                celula = ws.cell(row=linha_idx, column=col, value=exemplo.get(rotulo, ""))
                celula.border = borda
                celula.alignment = Alignment(horizontal="center")
        ws.freeze_panes = "A2"
        for col, rotulo in enumerate(colunas, start=1):
            ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = max(16, len(rotulo) + 4)
        validacao_categoria = DataValidation(
            type="list",
            formula1='"' + ",".join(CATEGORIAS_CONTAS_PAGAR) + '"',
            allow_blank=True,
            showDropDown=False,
        )
        validacao_categoria.error = "Selecione uma categoria válida."
        validacao_categoria.errorTitle = "Categoria inválida"
        ws.add_data_validation(validacao_categoria)
        validacao_categoria.add("G2:G1000")
        ws_instrucoes = wb.create_sheet("Instruções")
        instrucoes = [
            "INSTRUÇÕES DE IMPORTAÇÃO EM LOTE",
            "",
            "1. Preencha uma linha por título (conta a pagar).",
            "2. Mantenha a primeira linha (cabeçalho) sem alterações.",
            "3. Datas: use dd/mm/aaaa (ex.: 15/11/2026).",
            "4. Valores: use vírgula como separador decimal (ex.: 1.500,00).",
            "5. Tipo do Documento: Nota Fiscal, Boleto, Pix, Diversas, Aluguel, Imposto ou Folha Pag.",
            "6. Categoria (opcional): " + ", ".join(CATEGORIAS_CONTAS_PAGAR) + ".",
            "7. Parcelas: 1 = vencimento único; N > 1 = N parcelas mensais a partir da data de vencimento.",
            "8. O fornecedor é reutilizado por CNPJ (somente dígitos) ou nome; se não existir, é criado.",
            "9. Duplicidades podem ser ignoradas marcando a opção 'Ignorar duplicados' na importação.",
        ]
        for i, texto in enumerate(instrucoes, start=1):
            ws_instrucoes.cell(row=i, column=1, value=texto)
        ws_instrucoes.column_dimensions["A"].width = 110
        buffer = io.BytesIO()
        wb.save(buffer)
        return Response(
            content=buffer.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="modelo_contas_pagar.xlsx"'},
        )
    except Exception:
        logger.exception("Erro ao gerar modelo de importação")
        raise HTTPException(status_code=500, detail="Erro ao gerar modelo de importação") from None


_ALIASES_IMPORTACAO = {
    "fornecedor": "fornecedor",
    "nome fornecedor": "fornecedor",
    "nome do fornecedor": "fornecedor",
    "nome": "fornecedor",
    "credor": "fornecedor",
    "beneficiario": "fornecedor",
    "cnpj": "cnpj",
    "cpf cnpj": "cnpj",
    "cnpj cpf": "cnpj",
    "cnpj/cpf": "cnpj",
    "cpf/cnpj": "cnpj",
    "cpf": "cnpj",
    "tipo documento": "tipo_documento",
    "tipo do documento": "tipo_documento",
    "tipo_documento": "tipo_documento",
    "tipo": "tipo_documento",
    "numero nf": "numero_nf",
    "numero_nf": "numero_nf",
    "nf": "numero_nf",
    "nota fiscal": "numero_nf",
    "nota fiscal numero": "numero_nf",
    "data emissao": "data_emissao",
    "data de emissao": "data_emissao",
    "data_emissao": "data_emissao",
    "emissao": "data_emissao",
    "descricao": "descricao",
    "descricao da despesa": "descricao",
    "historico": "descricao",
    "categoria": "categoria",
    "valor total": "valor_total",
    "valor_total": "valor_total",
    "valor": "valor_total",
    "desconto": "desconto",
    "desconto comercial": "desconto",
    "data vencimento": "data_vencimento",
    "data de vencimento": "data_vencimento",
    "data_vencimento": "data_vencimento",
    "vencimento": "data_vencimento",
    "parcelas": "parcelas",
    "numero parcelas": "parcelas",
    "numero de parcelas": "parcelas",
    "qtd parcelas": "parcelas",
}


def _parse_data_cell(valor) -> date | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    if not texto:
        return None
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def _parse_num_cell(valor) -> Decimal | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float, Decimal)):
        if isinstance(valor, float) and not math.isfinite(valor):
            return None
        return dados.arredondar(valor)
    texto = str(valor).strip().replace("R$", "").replace(" ", "")
    if not texto:
        return None
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif texto.count(".") > 1:
        texto = texto.replace(".", "")
    try:
        return dados.arredondar(Decimal(texto))
    except Exception:
        return None


def _parse_int_cell(valor, padrao=None):
    if valor is None or valor == "":
        return padrao
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float, Decimal)):
        numero = float(valor)
        if not math.isfinite(numero) or not numero.is_integer():
            return None
        return int(numero)
    texto = str(valor).strip()
    if re.fullmatch(r"\d+(\.0+)?", texto):
        return int(float(texto))
    return None


def _texto_cell(valor) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    texto = str(valor).strip()
    return texto or None


def _gerar_parcelas_mensais(
    valor_total: Decimal, desconto: Decimal, data_vencimento: date, quantidade: int
) -> list[dict]:
    liquido = dados.arredondar(valor_total - desconto)
    total_centavos = int(liquido * 100)
    base = total_centavos // quantidade
    resto = total_centavos - base * quantidade
    parcelas = []
    for indice in range(quantidade):
        mes_idx = (data_vencimento.month - 1) + indice
        ano = data_vencimento.year + mes_idx // 12
        mes = mes_idx % 12 + 1
        ultimo_dia = calendar.monthrange(ano, mes)[1]
        dia = min(data_vencimento.day, ultimo_dia)
        venc = date(ano, mes, dia)
        centavos = base + (resto if indice == quantidade - 1 else 0)
        parcelas.append(
            {
                "numero": indice + 1,
                "data_vencimento": venc.isoformat(),
                "valor": float(Decimal(centavos) / Decimal("100")),
            }
        )
    return parcelas


def _obter_ou_criar_fornecedor_importacao(db, fornecedores: list[dict], nome: str, cnpj: str | None) -> dict:
    doc = normalizar_documento(cnpj)
    nome_norm = normalizar_texto(nome)
    if doc:
        for fornecedor in fornecedores:
            if normalizar_documento(fornecedor.get("cpf_cnpj")) == doc:
                return fornecedor
    if nome_norm:
        for fornecedor in fornecedores:
            if normalizar_texto(fornecedor.get("nome")) == nome_norm:
                return fornecedor
    agora = _agora_iso()
    payload = {
        "nome": nome,
        "cpf_cnpj": _limpar(cnpj),
        "ativo": True,
        "created_at": agora,
        "updated_at": agora,
    }
    resp = db.table("fornecedores").insert(payload).execute()
    if not resp.data:
        raise RuntimeError("Falha ao criar fornecedor na importação")
    fornecedores.append(resp.data[0])
    return resp.data[0]


def _chave_duplicidade(
    fornecedor_nome: str | None, cnpj: str | None, numero_nf: str | None, valor_total, data_vencimento
) -> tuple:
    base = normalizar_documento(cnpj) or normalizar_texto(fornecedor_nome)
    nf = _limpar(numero_nf)
    if nf:
        return (base, "nf", nf.casefold(), str(dados.arredondar(valor_total)))
    venc = data_vencimento.isoformat() if isinstance(data_vencimento, date) else str(data_vencimento or "")
    return (base, "venc", venc, str(dados.arredondar(valor_total)))


@router.post("/importar")
async def importar_titulos(
    file: UploadFile = File(...),
    simular: bool = Form(False),
    ignorar_duplicados: bool = Form(False),
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    filename = (file.filename or "").lower()
    if not filename.endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Formato inválido. Envie um arquivo .xlsx.")
    conteudo = await file.read(MAX_IMPORT_SIZE + 1)
    if len(conteudo) > MAX_IMPORT_SIZE:
        raise HTTPException(status_code=400, detail="Arquivo muito grande. O tamanho máximo é 10 MB.")
    if not conteudo:
        raise HTTPException(status_code=400, detail="Arquivo vazio.")
    try:
        wb = load_workbook(io.BytesIO(conteudo), data_only=True)
    except Exception:
        logger.exception("Falha ao ler planilha de contas a pagar")
        raise HTTPException(
            status_code=400, detail="Não foi possível ler o arquivo. Verifique se é um .xlsx válido."
        ) from None

    ws = wb.active
    linhas = list(ws.iter_rows(values_only=True))
    if not linhas or not any(linhas[0]):
        raise HTTPException(status_code=400, detail="A planilha está vazia ou sem cabeçalho.")
    colunas = {}
    for indice, valor in enumerate(linhas[0]):
        campo = _ALIASES_IMPORTACAO.get(normalizar_texto(valor))
        if campo and campo not in colunas:
            colunas[campo] = indice
    if not colunas:
        raise HTTPException(status_code=400, detail="Nenhuma coluna reconhecida. Use o modelo baixado em 'Modelo'.")

    fornecedores = dados.carregar_fornecedores(db)
    existentes = ler_paginado(
        db.table("contas_pagar")
        .select("fornecedor_id, fornecedor_nome, cnpj, numero_nf, valor_total, data_vencimento")
        .eq("ativo", True)
    )
    chaves_existentes = set()
    fornecedores_por_id = {f.get("id"): f for f in fornecedores}
    for titulo in existentes:
        cnpj_titulo = titulo.get("cnpj")
        if not normalizar_documento(cnpj_titulo) and titulo.get("fornecedor_id") in fornecedores_por_id:
            cnpj_titulo = (fornecedores_por_id[titulo["fornecedor_id"]] or {}).get("cpf_cnpj")
        venc = dados.parse_data(titulo.get("data_vencimento"))
        chaves_existentes.add(
            _chave_duplicidade(
                titulo.get("fornecedor_nome"),
                cnpj_titulo,
                titulo.get("numero_nf"),
                titulo.get("valor_total"),
                venc,
            )
        )

    dados_linhas = linhas[1:]
    total = 0
    ignoradas = 0
    importados = 0
    ignorados_duplicados = 0
    erros = []
    duplicados = []
    vistos = set()

    for numero_linha, linha in enumerate(dados_linhas, start=2):
        if all(celula is None or str(celula).strip() == "" for celula in linha):
            ignoradas += 1
            continue
        total += 1
        valores = {}
        for campo, indice in colunas.items():
            if indice < len(linha):
                valores[campo] = linha[indice]

        fornecedor_nome = _texto_cell(valores.get("fornecedor"))
        cnpj = _texto_cell(valores.get("cnpj"))
        tipo = normalizar_tipo_documento(valores.get("tipo_documento"))
        numero_nf = _texto_cell(valores.get("numero_nf"))
        data_emissao = _parse_data_cell(valores.get("data_emissao"))
        descricao = _texto_cell(valores.get("descricao"))
        categoria_bruta = _texto_cell(valores.get("categoria"))
        categoria = normalizar_categoria_contas_pagar(categoria_bruta) if categoria_bruta else None
        valor_total = _parse_num_cell(valores.get("valor_total"))
        desconto = _parse_num_cell(valores.get("desconto"))
        desconto = desconto if desconto is not None else Decimal("0")
        data_vencimento = _parse_data_cell(valores.get("data_vencimento"))
        quantidade_parcelas = _parse_int_cell(valores.get("parcelas"), padrao=1)

        faltantes = []
        if not fornecedor_nome:
            faltantes.append("fornecedor")
        if not tipo:
            faltantes.append("tipo_documento")
        if valor_total is None:
            faltantes.append("valor_total")
        if data_vencimento is None:
            faltantes.append("data_vencimento")
        if faltantes:
            erros.append(
                {
                    "linha": numero_linha,
                    "mensagem": f"Campos obrigatórios inválidos ou ausentes: {', '.join(faltantes)}.",
                }
            )
            continue
        if categoria_bruta and not categoria:
            erros.append(
                {
                    "linha": numero_linha,
                    "mensagem": f"Categoria inválida. Valores válidos: {', '.join(CATEGORIAS_CONTAS_PAGAR)}.",
                }
            )
            continue
        if valores.get("data_emissao") not in (None, "") and data_emissao is None:
            erros.append({"linha": numero_linha, "mensagem": "Data de emissão inválida."})
            continue
        if valor_total <= 0:
            erros.append({"linha": numero_linha, "mensagem": "Valor total deve ser maior que zero."})
            continue
        if desconto < 0 or desconto >= valor_total:
            erros.append(
                {
                    "linha": numero_linha,
                    "mensagem": "Desconto inválido (deve ser maior ou igual a zero e menor que o valor total).",
                }
            )
            continue
        if quantidade_parcelas is None or quantidade_parcelas < 1 or quantidade_parcelas > 120:
            erros.append(
                {"linha": numero_linha, "mensagem": "Quantidade de parcelas inválida (use um inteiro entre 1 e 120)."}
            )
            continue

        chave = _chave_duplicidade(fornecedor_nome, cnpj, numero_nf, valor_total, data_vencimento)
        duplicado = chave in chaves_existentes or chave in vistos
        if duplicado:
            duplicados.append(
                {
                    "linha": numero_linha,
                    "fornecedor": fornecedor_nome,
                    "numero_nf": numero_nf,
                    "valor_total": float(valor_total),
                    "data_vencimento": data_vencimento.isoformat(),
                }
            )
            vistos.add(chave)
            if ignorar_duplicados:
                ignorados_duplicados += 1
                continue

        parcelas = _gerar_parcelas_mensais(valor_total, desconto, data_vencimento, quantidade_parcelas)
        if simular:
            importados += 1
            vistos.add(chave)
            continue

        try:
            fornecedor = _obter_ou_criar_fornecedor_importacao(db, fornecedores, fornecedor_nome, cnpj)
            campos = {
                "fornecedor_id": fornecedor.get("id"),
                "fornecedor_nome": fornecedor.get("nome"),
                "cnpj": fornecedor.get("cpf_cnpj"),
                "tipo_documento": tipo,
                "numero_nf": numero_nf,
                "data_emissao": data_emissao.isoformat() if data_emissao else None,
                "descricao": descricao,
                "categoria": categoria,
                "valor_total": float(valor_total),
                "desconto": float(desconto),
                "data_vencimento": parcelas[0]["data_vencimento"],
                "criado_por": usuario.email,
                "atualizado_por": usuario.email,
            }
            titulo = _inserir_titulo_com_parcelas(db, campos, parcelas)
            _historiar(
                db,
                titulo["id"],
                "criacao",
                f"Título importado via planilha XLSX (linha {numero_linha}).",
                usuario.email,
            )
            importados += 1
            vistos.add(chave)
        except HTTPException as exc:
            erros.append({"linha": numero_linha, "mensagem": exc.detail})
        except Exception:
            logger.exception("Erro ao importar linha %d", numero_linha)
            erros.append({"linha": numero_linha, "mensagem": "Falha ao salvar no banco."})

    if total == 0 and not erros and ignoradas == 0:
        raise HTTPException(status_code=400, detail="Nenhuma linha com dados foi encontrada na planilha.")
    return {
        "simular": simular,
        "total": total,
        "importados": importados,
        "ignoradas": ignoradas,
        "ignorados_duplicados": ignorados_duplicados,
        "duplicados": duplicados,
        "erros": erros,
    }


def _recorrencia_resposta(db, template: dict, fornecedores: dict[int, dict] | None = None) -> dict:
    saida = dict(template)
    fid = template.get("fornecedor_id")
    if fornecedores is None:
        fornecedores = dados.mapa_fornecedores(db)
    saida["fornecedor_nome"] = ((fornecedores.get(fid) or {}).get("nome")) if fid is not None else None
    return saida


def _validar_recorrencia_payload(payload: RecorrenciaPayload, db, categoria_legada: str | None = None) -> dict:
    tipo = _validar_tipo_documento(payload.tipo_documento)
    categoria = _validar_categoria(payload.categoria, legado_permitido=categoria_legada)
    valor = _dec(payload.valor)
    if valor < 0:
        raise HTTPException(status_code=400, detail="O valor da recorrência não pode ser negativo.")
    if not 1 <= int(payload.dia_vencimento) <= 31:
        raise HTTPException(status_code=400, detail="O dia de vencimento deve estar entre 1 e 31.")
    fornecedor_id = payload.fornecedor_id
    if fornecedor_id is not None:
        _fornecedor_ou_404(db, fornecedor_id)
    return {
        "fornecedor_id": fornecedor_id,
        "tipo_documento": tipo,
        "descricao": payload.descricao.strip(),
        "categoria": categoria,
        "valor": float(valor),
        "dia_vencimento": int(payload.dia_vencimento),
    }


@router.get("/recorrencias/")
def listar_recorrencias(
    incluir_inativas: bool = Query(False),
    db=Depends(get_supabase),
):
    try:
        templates = ler_paginado(db.table("contas_pagar_recorrencias").select("*"))
        if not incluir_inativas:
            templates = [t for t in templates if t.get("ativo", True) is not False]
        fornecedores = dados.mapa_fornecedores(db)
        saida = [_recorrencia_resposta(db, t, fornecedores) for t in templates]
        saida.sort(key=lambda t: (normalizar_texto(t.get("descricao")), t.get("id") or 0))
        return saida
    except Exception:
        logger.exception("Erro ao listar recorrências")
        raise HTTPException(status_code=500, detail="Erro ao listar recorrências") from None


@router.post("/recorrencias/", status_code=201)
def criar_recorrencia(payload: RecorrenciaPayload, db=Depends(get_supabase)):
    try:
        registro = _validar_recorrencia_payload(payload, db)
        agora = _agora_iso()
        registro.update({"ativo": True, "created_at": agora, "updated_at": agora})
        resp = db.table("contas_pagar_recorrencias").insert(registro).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao criar recorrência.")
        return _recorrencia_resposta(db, resp.data[0])
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao criar recorrência")
        raise HTTPException(status_code=500, detail="Erro ao criar recorrência") from None


@router.get("/recorrencias/pendentes")
def recorrencias_pendentes(
    mes: str | None = Query(None),
    db=Depends(get_supabase),
):
    try:
        mes_ref = _validar_mes(mes)
        templates = ler_paginado(db.table("contas_pagar_recorrencias").select("*").eq("ativo", True))
        existentes = ler_paginado(
            db.table("contas_pagar")
            .select("recorrencia_id, mes_referencia")
            .eq("mes_referencia", mes_ref)
            .not_.is_("recorrencia_id", None)
        )
        gerados = {t.get("recorrencia_id") for t in existentes if t.get("recorrencia_id") is not None}
        fornecedores = dados.mapa_fornecedores(db)
        pendentes = [_recorrencia_resposta(db, t, fornecedores) for t in templates if t.get("id") not in gerados]
        pendentes.sort(key=lambda t: (normalizar_texto(t.get("descricao")), t.get("id") or 0))
        return pendentes
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao listar recorrências pendentes")
        raise HTTPException(status_code=500, detail="Erro ao listar recorrências pendentes") from None


@router.post("/recorrencias/gerar")
def gerar_recorrencias(
    mes: str | None = Query(None),
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    try:
        mes_ref = _validar_mes(mes)
        ano, mes_num = int(mes_ref[:4]), int(mes_ref[5:])
        ultimo_dia = calendar.monthrange(ano, mes_num)[1]
        templates = ler_paginado(db.table("contas_pagar_recorrencias").select("*").eq("ativo", True))
        existentes = ler_paginado(
            db.table("contas_pagar")
            .select("recorrencia_id, mes_referencia")
            .eq("mes_referencia", mes_ref)
            .not_.is_("recorrencia_id", None)
        )
        gerados = {t.get("recorrencia_id") for t in existentes if t.get("recorrencia_id") is not None}
        fornecedores = dados.mapa_fornecedores(db)
        criados = 0
        ignorados = 0
        titulos_criados = []
        for template in templates:
            if template.get("id") in gerados:
                ignorados += 1
                continue
            fid = template.get("fornecedor_id")
            fornecedor = fornecedores.get(fid) if fid is not None else None
            dia = min(int(template.get("dia_vencimento") or 1), ultimo_dia)
            vencimento = date(ano, mes_num, dia)
            valor = dados.arredondar(template.get("valor"))
            parcelas = [{"numero": 1, "data_vencimento": vencimento.isoformat(), "valor": float(valor)}]
            campos = {
                "fornecedor_id": fid if fornecedor else None,
                "fornecedor_nome": (fornecedor or {}).get("nome"),
                "cnpj": (fornecedor or {}).get("cpf_cnpj"),
                "tipo_documento": template.get("tipo_documento") or "Diversas",
                "numero_nf": None,
                "data_emissao": None,
                "descricao": template.get("descricao"),
                "categoria": template.get("categoria"),
                "valor_total": float(valor),
                "desconto": 0,
                "data_vencimento": vencimento.isoformat(),
                "recorrencia_id": template.get("id"),
                "mes_referencia": mes_ref,
                "criado_por": usuario.email,
                "atualizado_por": usuario.email,
            }
            titulo = _inserir_titulo_com_parcelas(db, campos, parcelas)
            _historiar(
                db,
                titulo["id"],
                "recorrencia",
                f"Gerado automaticamente pela recorrência #{template.get('id')} ({mes_ref}).",
                usuario.email,
            )
            criados += 1
            titulos_criados.append(
                {"id": titulo["id"], "codigo": titulo.get("codigo"), "recorrencia_id": template.get("id")}
            )
        return {"mes": mes_ref, "criados": criados, "ignorados": ignorados, "titulos": titulos_criados}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao gerar recorrências")
        raise HTTPException(status_code=500, detail="Erro ao gerar recorrências") from None


@router.get("/recorrencias/{recorrencia_id}")
def buscar_recorrencia(recorrencia_id: int, db=Depends(get_supabase)):
    try:
        resp = db.table("contas_pagar_recorrencias").select("*").eq("id", recorrencia_id).limit(1).execute()
        if not resp.data:
            raise HTTPException(status_code=404, detail="Recorrência não encontrada.")
        return _recorrencia_resposta(db, resp.data[0])
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao buscar recorrência")
        raise HTTPException(status_code=500, detail="Erro ao buscar recorrência") from None


@router.put("/recorrencias/{recorrencia_id}")
def atualizar_recorrencia(recorrencia_id: int, payload: RecorrenciaPayload, db=Depends(get_supabase)):
    try:
        check = (
            db.table("contas_pagar_recorrencias")
            .select("id, categoria")
            .eq("id", recorrencia_id)
            .limit(1)
            .execute()
        )
        if not check.data:
            raise HTTPException(status_code=404, detail="Recorrência não encontrada.")
        registro = _validar_recorrencia_payload(payload, db, categoria_legada=check.data[0].get("categoria"))
        registro["updated_at"] = _agora_iso()
        resp = db.table("contas_pagar_recorrencias").update(registro).eq("id", recorrencia_id).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao atualizar recorrência.")
        return _recorrencia_resposta(db, resp.data[0])
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao atualizar recorrência")
        raise HTTPException(status_code=500, detail="Erro ao atualizar recorrência") from None


@router.delete("/recorrencias/{recorrencia_id}")
def excluir_recorrencia(recorrencia_id: int, db=Depends(get_supabase)):
    try:
        check = db.table("contas_pagar_recorrencias").select("id").eq("id", recorrencia_id).limit(1).execute()
        if not check.data:
            raise HTTPException(status_code=404, detail="Recorrência não encontrada.")
        db.table("contas_pagar_recorrencias").update({"ativo": False, "updated_at": _agora_iso()}).eq(
            "id", recorrencia_id
        ).execute()
        return {"success": True, "message": "Recorrência excluída com sucesso."}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao excluir recorrência")
        raise HTTPException(status_code=500, detail="Erro ao excluir recorrência") from None


def _validar_valores_baixa(valor_pago, juros, multa, desconto, saldo_disponivel: Decimal) -> dict:
    valor = _dec(valor_pago)
    juros_d = _dec(juros)
    multa_d = _dec(multa)
    desconto_d = _dec(desconto)
    if valor <= 0:
        raise HTTPException(status_code=400, detail="O valor pago deve ser maior que zero.")
    if juros_d < 0 or multa_d < 0 or desconto_d < 0:
        raise HTTPException(status_code=400, detail="Juros, multa e desconto não podem ser negativos.")
    if valor + desconto_d > dados.arredondar(saldo_disponivel) + Decimal("0.01"):
        raise HTTPException(status_code=400, detail="A baixa excede o saldo em aberto da parcela.")
    return {
        "valor_pago": float(valor),
        "juros": float(juros_d),
        "multa": float(multa_d),
        "desconto": float(desconto_d),
    }


def _serializar_baixa(raw: dict) -> dict:
    saida = dict(raw)
    valor_pago = dados.arredondar(raw.get("valor_pago"))
    juros = dados.arredondar(raw.get("juros"))
    multa = dados.arredondar(raw.get("multa"))
    desconto = dados.arredondar(raw.get("desconto"))
    saida.update(
        {
            "valor_pago": float(valor_pago),
            "juros": float(juros),
            "multa": float(multa),
            "desconto": float(desconto),
            "desembolso": float(dados.arredondar(valor_pago + juros + multa)),
        }
    )
    return saida


def _buscar_baixa_raw(db, baixa_id: int) -> dict | None:
    resp = db.table("contas_pagar_baixas").select("*").eq("id", baixa_id).limit(1).execute()
    return resp.data[0] if resp.data else None


def _buscar_baixa_por_chave(db, chave: str) -> dict | None:
    resp = db.table("contas_pagar_baixas").select("*").eq("idempotency_key", chave).limit(1).execute()
    return resp.data[0] if resp.data else None


def _baixa_resposta(db, baixa_id: int) -> dict:
    raw = _buscar_baixa_raw(db, baixa_id)
    if not raw:
        raise HTTPException(status_code=500, detail="Baixa não encontrada após gravação.")
    return _serializar_baixa(raw)


def _descricao_comprovante(titulo: dict, parcela_numero, total_parcelas) -> str:
    fornecedor = _limpar(titulo.get("fornecedor_nome")) or "Sem fornecedor"
    if _limpar(titulo.get("numero_nf")):
        return f"{fornecedor} · parcela {parcela_numero}/{total_parcelas}"
    referencia = _limpar(titulo.get("codigo")) or "sem número"
    return f"{fornecedor} · {referencia} · parcela {parcela_numero}/{total_parcelas}"


def _payload_comprovante(titulo: dict, parcela: dict, dados_baixa: dict, total_parcelas: int) -> dict:
    tipo_baixa = _limpar(dados_baixa.get("tipo_documento")) or _limpar(titulo.get("tipo_documento")) or "Diversas"
    tipo_comprovante = "Diversas" if tipo_baixa == "Nota Fiscal" else tipo_baixa
    numero_parcela = parcela.get("numero") or 1
    descricao = _descricao_comprovante(titulo, numero_parcela, total_parcelas)
    data_vencimento = parcela.get("data_vencimento")
    if isinstance(data_vencimento, date):
        data_vencimento = data_vencimento.isoformat()
    valor_pago = float(dados.arredondar(dados_baixa.get("valor_pago")))
    valor_juros = float(
        dados.arredondar(dados.decimal_valor(dados_baixa.get("juros")) + dados.decimal_valor(dados_baixa.get("multa")))
    )
    return {
        "tipo_documento": tipo_comprovante,
        "numero_nf": _limpar(titulo.get("numero_nf")),
        "data_emissao": titulo.get("data_emissao") if tipo_baixa == "Nota Fiscal" else None,
        "nome": titulo.get("fornecedor_nome"),
        "cnpj": titulo.get("cnpj"),
        "data_pagamento": dados_baixa.get("data_pagamento"),
        "data_vencimento": data_vencimento,
        "descricao": descricao,
        "forma_pagamento": dados_baixa.get("forma_pagamento"),
        "valor_total": valor_pago,
        "valor_pago": valor_pago,
        "valor_juros": valor_juros,
        "valor_liquido": valor_pago,
    }


def _montar_item_baixa(
    titulo: dict,
    parcela: dict,
    dados_baixa: dict,
    total_parcelas: int,
    usuario_email: str,
    chave: str,
    acao_hist: str,
    detalhes_hist: str,
) -> dict:
    comprovante = _payload_comprovante(titulo, parcela, dados_baixa, total_parcelas)
    return {
        "conta_id": titulo.get("id"),
        "parcela_id": parcela.get("id"),
        "data_pagamento": dados_baixa.get("data_pagamento"),
        "valor_pago": float(dados.arredondar(dados_baixa.get("valor_pago"))),
        "juros": float(dados.arredondar(dados_baixa.get("juros"))),
        "multa": float(dados.arredondar(dados_baixa.get("multa"))),
        "desconto": float(dados.arredondar(dados_baixa.get("desconto"))),
        "forma_pagamento": dados_baixa.get("forma_pagamento"),
        "tipo_documento": dados_baixa.get("tipo_documento"),
        "observacao": dados_baixa.get("observacao"),
        "idempotency_key": chave,
        "usuario": usuario_email,
        "comprovante": comprovante,
        "historico": {"acao": acao_hist, "detalhes": detalhes_hist, "usuario": usuario_email},
    }


def _rpc_indisponivel(exc: Exception) -> bool:
    texto = str(getattr(exc, "message", "") or exc).lower()
    return any(
        marca in texto
        for marca in ("rpc desconhecida", "could not find the function", "pgrst202", "schema cache", "does not exist")
    )


def _fallback_baixas(db, itens: list[dict]) -> list[dict]:
    criadas = []
    comprovantes_criados = []
    historicos_criados = []
    resultados = []
    try:
        for item in itens:
            existente = _buscar_baixa_por_chave(db, item.get("idempotency_key"))
            if existente:
                resultados.append(
                    {
                        "baixa_id": existente.get("id"),
                        "comprovante_id": existente.get("comprovante_id"),
                        "parcela_id": existente.get("parcela_id"),
                        "idempotency_key": item.get("idempotency_key"),
                        "existente": True,
                    }
                )
                continue
            agora = _agora_iso()
            payload_baixa = {
                "conta_id": item.get("conta_id"),
                "parcela_id": item.get("parcela_id"),
                "data_pagamento": item.get("data_pagamento"),
                "valor_pago": item.get("valor_pago"),
                "juros": item.get("juros"),
                "multa": item.get("multa"),
                "desconto": item.get("desconto"),
                "forma_pagamento": item.get("forma_pagamento"),
                "tipo_documento": item.get("tipo_documento"),
                "observacao": item.get("observacao"),
                "idempotency_key": item.get("idempotency_key"),
                "usuario": item.get("usuario"),
                "created_at": agora,
                "updated_at": agora,
            }
            resp_baixa = db.table("contas_pagar_baixas").insert(payload_baixa).execute()
            if not resp_baixa.data:
                raise RuntimeError("Falha ao inserir baixa.")
            baixa = resp_baixa.data[0]
            criadas.append(baixa)
            comprovante_payload = dict(item.get("comprovante") or {})
            comprovante_payload.update(
                {
                    "conta_pagar_id": item.get("conta_id"),
                    "data_registro": agora,
                }
            )
            resp_comp = db.table("comprovantes").insert(comprovante_payload).execute()
            if not resp_comp.data:
                raise RuntimeError("Falha ao inserir comprovante.")
            comprovante = resp_comp.data[0]
            comprovantes_criados.append(comprovante)
            db.table("contas_pagar_baixas").update({"comprovante_id": comprovante["id"]}).eq(
                "id", baixa["id"]
            ).execute()
            db.table("comprovantes").update({"conta_pagar_baixa_id": baixa["id"]}).eq("id", comprovante["id"]).execute()
            historico = item.get("historico") or {}
            resp_hist = (
                db.table("contas_pagar_historico")
                .insert(
                    {
                        "conta_id": item.get("conta_id"),
                        "acao": historico.get("acao") or "baixa",
                        "detalhes": historico.get("detalhes"),
                        "usuario": historico.get("usuario"),
                        "created_at": agora,
                    }
                )
                .execute()
            )
            if resp_hist.data:
                historicos_criados.append(resp_hist.data[0])
            resultados.append(
                {
                    "baixa_id": baixa["id"],
                    "comprovante_id": comprovante["id"],
                    "parcela_id": item.get("parcela_id"),
                    "idempotency_key": item.get("idempotency_key"),
                    "existente": False,
                }
            )
        return resultados
    except Exception:
        for historico in reversed(historicos_criados):
            db.table("contas_pagar_historico").delete().eq("id", historico.get("id")).execute()
        for comprovante in reversed(comprovantes_criados):
            db.table("comprovantes").delete().eq("id", comprovante.get("id")).execute()
        for baixa in reversed(criadas):
            db.table("contas_pagar_baixas").delete().eq("id", baixa.get("id")).execute()
        raise


def _executar_baixas(db, itens: list[dict]) -> list[dict]:
    try:
        resp = db.rpc("criar_baixas_com_comprovantes", {"p_baixas": itens}).execute()
        resultado = resp.data or []
        if isinstance(resultado, dict):
            resultado = [resultado]
        return list(resultado)
    except Exception as exc:
        if _rpc_indisponivel(exc):
            logger.warning("RPC de baixas indisponível; usando rollback compensatório.")
            return _fallback_baixas(db, itens)
        raise


def _encontrar_parcela_enriquecida(titulo: dict, parcela_id: int) -> dict | None:
    for parcela in titulo.get("parcelas") or []:
        if parcela.get("id") == parcela_id:
            return parcela
    return None


def _titulo_ativo_ou_409(titulo: dict) -> None:
    if titulo.get("status") == "Cancelado" or titulo.get("ativo") is False:
        raise HTTPException(status_code=409, detail="Título cancelado não aceita movimentações de baixa.")


@router.post("/baixas/lote", status_code=201)
def criar_baixas_em_lote(
    payload: BaixaMassaCreate,
    response: Response,
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    try:
        chave_lote = _limpar(payload.idempotency_key)
        if not chave_lote:
            raise HTTPException(status_code=400, detail="Informe a chave de idempotência do lote.")
        if not payload.itens:
            raise HTTPException(status_code=400, detail="Selecione ao menos uma parcela para baixar.")
        data_pagamento = _validar_data_iso(payload.data_pagamento, "Data de pagamento").isoformat()
        forma = _validar_forma_pagamento(payload.forma_pagamento)
        observacao = _limpar(payload.observacao)
        parcela_ids = [item.parcela_id for item in payload.itens]
        if len(set(parcela_ids)) != len(parcela_ids):
            raise HTTPException(status_code=400, detail="Parcela repetida no lote.")
        chaves = []
        for item in payload.itens:
            chave = f"{chave_lote}:{item.parcela_id}"
            if len(chave) > 96:
                raise HTTPException(status_code=400, detail="Chave de idempotência muito longa.")
            chaves.append(chave)

        existentes_por_chave = {}
        for lote in em_lotes(chaves):
            resp_existentes = db.table("contas_pagar_baixas").select("*").in_("idempotency_key", lote).execute()
            for baixa in resp_existentes.data or []:
                existentes_por_chave[baixa.get("idempotency_key")] = baixa
        if existentes_por_chave:
            if len(existentes_por_chave) == len(chaves):
                response.status_code = 200
                itens_resp = [_serializar_baixa(existentes_por_chave[chave]) for chave in chaves]
                total_pago = sum((dados.decimal_valor(i["valor_pago"]) for i in itens_resp), Decimal("0"))
                total_desembolso = sum((dados.decimal_valor(i["desembolso"]) for i in itens_resp), Decimal("0"))
                return {
                    "itens": itens_resp,
                    "quantidade": len(itens_resp),
                    "total_pago": float(dados.arredondar(total_pago)),
                    "total_desembolso": float(dados.arredondar(total_desembolso)),
                }
            raise HTTPException(
                status_code=409, detail="Lote já processado parcialmente; verifique as baixas existentes."
            )

        cache_titulos = {}
        itens_rpc = []
        for item in payload.itens:
            parcela_resp = db.table("contas_pagar_parcelas").select("*").eq("id", item.parcela_id).limit(1).execute()
            if not parcela_resp.data:
                raise HTTPException(status_code=404, detail=f"Parcela #{item.parcela_id} não encontrada.")
            parcela_raw = parcela_resp.data[0]
            conta_id = parcela_raw.get("conta_id")
            if conta_id not in cache_titulos:
                cache_titulos[conta_id] = dados.carregar_titulo_por_id(db, conta_id)
            titulo = cache_titulos[conta_id]
            if not titulo:
                raise HTTPException(status_code=404, detail=f"Título #{conta_id} não encontrado.")
            _titulo_ativo_ou_409(titulo)
            parcela = _encontrar_parcela_enriquecida(titulo, item.parcela_id)
            if not parcela:
                raise HTTPException(status_code=404, detail=f"Parcela #{item.parcela_id} não pertence ao título.")
            valores = _validar_valores_baixa(
                item.valor_pago, item.juros, item.multa, item.desconto, dados.decimal_valor(parcela.get("saldo"))
            )
            tipo_documento = _resolver_tipo_documento_baixa(payload.tipo_documento, titulo)
            dados_baixa = {
                "data_pagamento": data_pagamento,
                "forma_pagamento": forma,
                "tipo_documento": tipo_documento,
                "observacao": observacao,
                **valores,
            }
            chave = f"{chave_lote}:{item.parcela_id}"
            detalhes = (
                f"Baixa em lote ({chave_lote}): {tipo_documento} "
                f"{titulo.get('numero_nf') or titulo.get('codigo')} · parcela "
                f"{parcela.get('numero')}/{len(titulo.get('parcelas') or [])} — "
                f"principal {formatar_moeda_br(valores['valor_pago'])}, juros {formatar_moeda_br(valores['juros'])}, "
                f"multa {formatar_moeda_br(valores['multa'])}, desconto {formatar_moeda_br(valores['desconto'])}."
            )
            itens_rpc.append(
                _montar_item_baixa(
                    titulo,
                    parcela,
                    dados_baixa,
                    len(titulo.get("parcelas") or []),
                    usuario.email,
                    chave,
                    "baixa",
                    detalhes,
                )
            )

        resultados = _executar_baixas(db, itens_rpc)
        resposta_itens = []
        for resultado in resultados:
            baixa_id = resultado.get("baixa_id") or resultado.get("id")
            resposta_itens.append(_baixa_resposta(db, baixa_id))
        total_pago = sum((dados.decimal_valor(i["valor_pago"]) for i in resposta_itens), Decimal("0"))
        total_desembolso = sum((dados.decimal_valor(i["desembolso"]) for i in resposta_itens), Decimal("0"))
        return {
            "itens": resposta_itens,
            "quantidade": len(resposta_itens),
            "total_pago": float(dados.arredondar(total_pago)),
            "total_desembolso": float(dados.arredondar(total_desembolso)),
        }
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao criar baixas em lote")
        raise HTTPException(status_code=500, detail="Erro ao criar baixas em lote") from None


def _baixa_ou_404(db, baixa_id: int) -> dict:
    raw = _buscar_baixa_raw(db, baixa_id)
    if not raw:
        raise HTTPException(status_code=404, detail="Baixa não encontrada.")
    return raw


@router.put("/baixas/{baixa_id}")
def atualizar_baixa(
    baixa_id: int,
    payload: BaixaUpdate,
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    try:
        baixa = _baixa_ou_404(db, baixa_id)
        titulo = dados.carregar_titulo_por_id(db, baixa.get("conta_id"))
        if not titulo:
            raise HTTPException(status_code=404, detail="Título da baixa não encontrado.")
        _titulo_ativo_ou_409(titulo)
        parcela = _encontrar_parcela_enriquecida(titulo, baixa.get("parcela_id"))
        if not parcela:
            raise HTTPException(status_code=404, detail="Parcela da baixa não encontrada.")
        data_pagamento = _validar_data_iso(payload.data_pagamento, "Data de pagamento").isoformat()
        forma = _validar_forma_pagamento(payload.forma_pagamento)
        tipo_documento = _resolver_tipo_documento_baixa(
            payload.tipo_documento, titulo, atual=baixa.get("tipo_documento")
        )
        saldo_disponivel = (
            dados.decimal_valor(parcela.get("saldo"))
            + dados.decimal_valor(baixa.get("valor_pago"))
            + dados.decimal_valor(baixa.get("desconto"))
        )
        valores = _validar_valores_baixa(
            payload.valor_pago, payload.juros, payload.multa, payload.desconto, saldo_disponivel
        )
        atualizado = {
            "data_pagamento": data_pagamento,
            "forma_pagamento": forma,
            "tipo_documento": tipo_documento,
            "observacao": _limpar(payload.observacao),
            "atualizado_por": usuario.email,
            "updated_at": _agora_iso(),
            **valores,
        }
        resp = db.table("contas_pagar_baixas").update(atualizado).eq("id", baixa_id).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao atualizar baixa.")
        baixa_atualizada = resp.data[0]
        _sincronizar_comprovante_baixa(db, titulo, parcela, baixa_atualizada, len(titulo.get("parcelas") or []))
        detalhes = (
            f"Baixa editada ({tipo_documento}): data {baixa.get('data_pagamento')} → {data_pagamento}; "
            f"principal {formatar_moeda_br(dados.arredondar(baixa.get('valor_pago')))} → "
            f"{formatar_moeda_br(valores['valor_pago'])}; juros {formatar_moeda_br(valores['juros'])}; "
            f"multa {formatar_moeda_br(valores['multa'])}; desconto {formatar_moeda_br(valores['desconto'])}."
        )
        _historiar(db, baixa.get("conta_id"), "edicao_baixa", detalhes, usuario.email)
        return _serializar_baixa(baixa_atualizada)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao atualizar baixa")
        raise HTTPException(status_code=500, detail="Erro ao atualizar baixa") from None


def _sincronizar_comprovante_baixa(db, titulo: dict, parcela: dict, baixa: dict, total_parcelas: int) -> None:
    comprovante_id = baixa.get("comprovante_id")
    if not comprovante_id:
        comprovante_id = baixa.get("id")
    comprovante_payload = _payload_comprovante(
        titulo,
        {"numero": parcela.get("numero"), "data_vencimento": parcela.get("data_vencimento")},
        baixa,
        total_parcelas,
    )
    existente = None
    if baixa.get("comprovante_id"):
        resp = db.table("comprovantes").select("id").eq("id", baixa["comprovante_id"]).limit(1).execute()
        if resp.data:
            existente = resp.data[0]
    if existente:
        campos = {
            "tipo_documento": comprovante_payload["tipo_documento"],
            "numero_nf": comprovante_payload["numero_nf"],
            "data_emissao": comprovante_payload["data_emissao"],
            "descricao": comprovante_payload["descricao"],
            "data_pagamento": comprovante_payload["data_pagamento"],
            "data_vencimento": comprovante_payload["data_vencimento"],
            "valor_pago": comprovante_payload["valor_pago"],
            "valor_juros": comprovante_payload["valor_juros"],
            "valor_total": comprovante_payload["valor_total"],
            "valor_liquido": comprovante_payload["valor_liquido"],
            "forma_pagamento": comprovante_payload["forma_pagamento"],
        }
        db.table("comprovantes").update(campos).eq("id", existente["id"]).execute()
        return
    payload_insert = dict(comprovante_payload)
    payload_insert.update(
        {
            "conta_pagar_id": baixa.get("conta_id"),
            "conta_pagar_baixa_id": baixa.get("id"),
            "data_registro": _agora_iso(),
        }
    )
    resp = db.table("comprovantes").insert(payload_insert).execute()
    if resp.data:
        db.table("contas_pagar_baixas").update({"comprovante_id": resp.data[0]["id"]}).eq("id", baixa["id"]).execute()


@router.delete("/baixas/{baixa_id}")
def estornar_baixa(
    baixa_id: int,
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    try:
        baixa = _baixa_ou_404(db, baixa_id)
        comprovante_id = baixa.get("comprovante_id")
        if comprovante_id:
            db.table("comprovantes").delete().eq("id", comprovante_id).execute()
        db.table("contas_pagar_baixas").delete().eq("id", baixa_id).execute()
        detalhes = (
            f"Baixa estornada: data {baixa.get('data_pagamento')}, principal "
            f"{formatar_moeda_br(dados.arredondar(baixa.get('valor_pago')))}, juros "
            f"{formatar_moeda_br(dados.arredondar(baixa.get('juros')))}, multa "
            f"{formatar_moeda_br(dados.arredondar(baixa.get('multa')))}, desconto "
            f"{formatar_moeda_br(dados.arredondar(baixa.get('desconto')))}."
        )
        _historiar(db, baixa.get("conta_id"), "estorno_baixa", detalhes, usuario.email)
        return {"success": True, "message": "Baixa estornada com sucesso.", "baixa_id": baixa_id}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao estornar baixa")
        raise HTTPException(status_code=500, detail="Erro ao estornar baixa") from None


@router.post("/", status_code=201)
def criar_conta_pagar(
    payload: ContaCreate,
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    try:
        tipo = _validar_tipo_documento(payload.tipo_documento) if _limpar(payload.tipo_documento) else None
        categoria = _validar_categoria(payload.categoria)
        valor_total = _dec(payload.valor_total)
        desconto = _dec(payload.desconto)
        data_emissao = None
        if payload.data_emissao:
            data_emissao = _validar_data_iso(payload.data_emissao, "Data de emissão").isoformat()
        parcelas = _validar_parcelas(payload.parcelas, valor_total, desconto, payload.data_vencimento)
        fornecedor_id, fornecedor_nome, cnpj = _resolver_fornecedor_snapshot(
            db, payload.fornecedor_id, payload.fornecedor_nome, payload.cnpj
        )
        campos = {
            "fornecedor_id": fornecedor_id,
            "fornecedor_nome": fornecedor_nome,
            "cnpj": cnpj,
            "tipo_documento": tipo,
            "numero_nf": _limpar(payload.numero_nf),
            "data_emissao": data_emissao,
            "descricao": _limpar(payload.descricao),
            "categoria": categoria,
            "valor_total": float(valor_total),
            "desconto": float(desconto),
            "data_vencimento": parcelas[0]["data_vencimento"],
            "recorrencia_id": None,
            "mes_referencia": None,
            "criado_por": usuario.email,
            "atualizado_por": usuario.email,
        }
        titulo = _inserir_titulo_com_parcelas(db, campos, parcelas)
        _historiar(
            db,
            titulo["id"],
            "criacao",
            f"Título criado: {tipo or 'Documento'} {campos.get('numero_nf') or titulo.get('codigo')} — "
            f"{len(parcelas)} parcela(s), total {formatar_moeda_br(valor_total)}.",
            usuario.email,
        )
        return dados.carregar_titulo_por_id(db, titulo["id"])
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao criar conta a pagar")
        raise HTTPException(status_code=500, detail="Erro ao criar conta a pagar") from None


@router.get("/{conta_id}")
def buscar_conta_pagar(conta_id: int, db=Depends(get_supabase)):
    try:
        titulo = dados.carregar_titulo_por_id(db, conta_id)
        if not titulo:
            raise HTTPException(status_code=404, detail="Título não encontrado.")
        return titulo
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao buscar conta a pagar")
        raise HTTPException(status_code=500, detail="Erro ao buscar conta a pagar") from None


@router.get("/{conta_id}/historico")
def historico_conta_pagar(conta_id: int, db=Depends(get_supabase)):
    try:
        _conta_raw_ou_404(db, conta_id)
        registros = ler_paginado(db.table("contas_pagar_historico").select("*").eq("conta_id", conta_id))
        registros.sort(key=lambda r: (str(r.get("created_at") or ""), r.get("id") or 0), reverse=True)
        return registros
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao buscar histórico do título")
        raise HTTPException(status_code=500, detail="Erro ao buscar histórico do título") from None


@router.put("/{conta_id}")
def atualizar_conta_pagar(
    conta_id: int,
    payload: ContaUpdate,
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    try:
        atual = _conta_raw_ou_404(db, conta_id)
        if atual.get("ativo") is False:
            raise HTTPException(status_code=409, detail="Título cancelado não pode ser editado.")
        if _tem_baixas(db, conta_id):
            raise HTTPException(
                status_code=409,
                detail="Título com baixa não pode ser editado. Estorne as baixas primeiro.",
            )
        dados_payload = payload.model_dump(exclude_unset=True)

        tipo = atual.get("tipo_documento")
        if "tipo_documento" in dados_payload and dados_payload["tipo_documento"] is not None:
            tipo = _validar_tipo_documento(dados_payload["tipo_documento"])
        categoria_atual = _limpar(atual.get("categoria"))
        if "categoria" in dados_payload:
            categoria = _validar_categoria(dados_payload["categoria"], legado_permitido=categoria_atual)
        else:
            categoria = categoria_atual
        valor_total = _dec(dados_payload.get("valor_total", atual.get("valor_total")))
        desconto = _dec(dados_payload.get("desconto", atual.get("desconto")))
        data_emissao = atual.get("data_emissao")
        if "data_emissao" in dados_payload:
            data_emissao = (
                _validar_data_iso(dados_payload["data_emissao"], "Data de emissão").isoformat()
                if dados_payload["data_emissao"]
                else None
            )

        fornecedor_id = atual.get("fornecedor_id")
        fornecedor_nome = atual.get("fornecedor_nome")
        cnpj = atual.get("cnpj")
        if "fornecedor_id" in dados_payload:
            novo_fid = dados_payload["fornecedor_id"]
            if novo_fid is not None:
                fornecedor_id, fornecedor_nome, cnpj = _resolver_fornecedor_snapshot(db, novo_fid)
            else:
                fornecedor_id = None
                fornecedor_nome = _limpar(dados_payload.get("fornecedor_nome", fornecedor_nome))
                cnpj = _limpar(dados_payload.get("cnpj", cnpj))
        elif "fornecedor_nome" in dados_payload or "cnpj" in dados_payload:
            fornecedor_nome = _limpar(dados_payload.get("fornecedor_nome", fornecedor_nome))
            cnpj = _limpar(dados_payload.get("cnpj", cnpj))

        if "parcelas" in dados_payload and dados_payload["parcelas"] is not None:
            parcelas = _validar_parcelas(dados_payload["parcelas"], valor_total, desconto)
            substituir_parcelas = True
        else:
            parcelas_atuais = ler_paginado(db.table("contas_pagar_parcelas").select("*").eq("conta_id", conta_id))
            parcelas_atuais.sort(key=lambda p: (p.get("numero") or 0, p.get("id") or 0))
            parcelas = [
                {
                    "numero": p.get("numero"),
                    "data_vencimento": str(p.get("data_vencimento"))[:10],
                    "valor": float(p.get("valor") or 0),
                }
                for p in parcelas_atuais
            ]
            liquido = dados.arredondar(valor_total - desconto)
            soma = sum((dados.decimal_valor(p["valor"]) for p in parcelas), Decimal("0"))
            if not parcelas or abs(dados.arredondar(soma) - liquido) > Decimal("0.01"):
                raise HTTPException(
                    status_code=400,
                    detail="Informe as parcelas atualizadas para fechar com o novo valor total menos desconto.",
                )
            substituir_parcelas = False

        atualizacao = {
            "fornecedor_id": fornecedor_id,
            "fornecedor_nome": fornecedor_nome,
            "cnpj": cnpj,
            "tipo_documento": tipo,
            "numero_nf": _limpar(dados_payload.get("numero_nf", atual.get("numero_nf"))),
            "data_emissao": data_emissao,
            "descricao": _limpar(dados_payload.get("descricao", atual.get("descricao"))),
            "categoria": categoria,
            "valor_total": float(valor_total),
            "desconto": float(desconto),
            "data_vencimento": parcelas[0]["data_vencimento"],
            "atualizado_por": usuario.email,
            "updated_at": _agora_iso(),
        }
        resp = db.table("contas_pagar").update(atualizacao).eq("id", conta_id).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao atualizar título.")
        if substituir_parcelas:
            antigas = ler_paginado(db.table("contas_pagar_parcelas").select("*").eq("conta_id", conta_id))
            db.table("contas_pagar_parcelas").delete().eq("conta_id", conta_id).execute()
            try:
                for parcela in parcelas:
                    db.table("contas_pagar_parcelas").insert({**parcela, "conta_id": conta_id}).execute()
            except Exception:
                for antiga in antigas:
                    db.table("contas_pagar_parcelas").insert(
                        {
                            "conta_id": conta_id,
                            "numero": antiga.get("numero"),
                            "data_vencimento": antiga.get("data_vencimento"),
                            "valor": antiga.get("valor"),
                        }
                    ).execute()
                raise
        _historiar(
            db,
            conta_id,
            "edicao",
            "Título atualizado (cabeçalho/parcelas).",
            usuario.email,
        )
        return dados.carregar_titulo_por_id(db, conta_id)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao atualizar conta a pagar")
        raise HTTPException(status_code=500, detail="Erro ao atualizar conta a pagar") from None


@router.delete("/{conta_id}")
def cancelar_conta_pagar(
    conta_id: int,
    payload: CancelamentoPayload | None = Body(None),
    motivo: str | None = Query(None),
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    try:
        atual = _conta_raw_ou_404(db, conta_id)
        if atual.get("ativo") is False:
            raise HTTPException(status_code=409, detail="Título já está cancelado.")
        if _tem_baixas(db, conta_id):
            raise HTTPException(
                status_code=409,
                detail="Título com baixa não pode ser cancelado. Estorne as baixas primeiro.",
            )
        motivo_final = _limpar(payload.motivo if payload else motivo)
        if not motivo_final:
            raise HTTPException(status_code=400, detail="Informe o motivo do cancelamento.")
        excluir_manutencoes = bool(payload and payload.excluir_manutencoes)
        if excluir_manutencoes and "manutencao" not in (usuario.permissoes or []):
            raise HTTPException(
                status_code=403,
                detail="Sem permissão para excluir manutenções vinculadas.",
            )
        vinculadas = []
        if excluir_manutencoes:
            vinculadas = (
                db.table("manutencoes")
                .select("id")
                .eq("conta_pagar_id", conta_id)
                .execute()
                .data
                or []
            )
        agora = _agora_iso()
        atualizacao = {
            "ativo": False,
            "cancelado_por": usuario.email,
            "cancelado_em": agora,
            "motivo_cancelamento": motivo_final,
            "atualizado_por": usuario.email,
            "updated_at": agora,
        }
        db.table("contas_pagar").update(atualizacao).eq("id", conta_id).execute()
        manutencoes_excluidas = 0
        if excluir_manutencoes and vinculadas:
            db.table("manutencoes").delete().eq("conta_pagar_id", conta_id).execute()
            manutencoes_excluidas = len(vinculadas)
        detalhe = f"Título cancelado. Motivo: {motivo_final}"
        if manutencoes_excluidas:
            detalhe += f" Manutenção(ões) vinculada(s) excluída(s): {manutencoes_excluidas}."
        _historiar(db, conta_id, "cancelamento", detalhe, usuario.email)
        mensagem = "Título cancelado com sucesso."
        if manutencoes_excluidas:
            mensagem = f"Título cancelado e {manutencoes_excluidas} manutenção(ões) vinculada(s) excluída(s)."
        return {
            "success": True,
            "message": mensagem,
            "id": conta_id,
            "manutencoes_excluidas": manutencoes_excluidas,
        }
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao cancelar conta a pagar")
        raise HTTPException(status_code=500, detail="Erro ao cancelar conta a pagar") from None


@router.post("/{conta_id}/baixas", status_code=201)
def criar_baixa(
    conta_id: int,
    payload: BaixaCreate,
    response: Response,
    usuario: UsuarioAutenticado = Depends(get_current_user),
    db=Depends(get_supabase),
):
    try:
        chave = _limpar(payload.idempotency_key) or str(uuid.uuid4())
        if len(chave) > 96:
            raise HTTPException(status_code=400, detail="Chave de idempotência muito longa.")
        existente = _buscar_baixa_por_chave(db, chave)
        if existente:
            response.status_code = 200
            return _serializar_baixa(existente)
        titulo = dados.carregar_titulo_por_id(db, conta_id)
        if not titulo:
            raise HTTPException(status_code=404, detail="Título não encontrado.")
        _titulo_ativo_ou_409(titulo)
        parcela = _encontrar_parcela_enriquecida(titulo, payload.parcela_id)
        if not parcela:
            raise HTTPException(status_code=404, detail="Parcela não encontrada neste título.")
        data_pagamento = _validar_data_iso(payload.data_pagamento, "Data de pagamento").isoformat()
        forma = _validar_forma_pagamento(payload.forma_pagamento)
        tipo_documento = _resolver_tipo_documento_baixa(payload.tipo_documento, titulo)
        valores = _validar_valores_baixa(
            payload.valor_pago,
            payload.juros,
            payload.multa,
            payload.desconto,
            dados.decimal_valor(parcela.get("saldo")),
        )
        dados_baixa = {
            "data_pagamento": data_pagamento,
            "forma_pagamento": forma,
            "tipo_documento": tipo_documento,
            "observacao": _limpar(payload.observacao),
            **valores,
        }
        detalhes = (
            f"Baixa registrada: {tipo_documento} {titulo.get('numero_nf') or titulo.get('codigo')} · "
            f"parcela {parcela.get('numero')}/{len(titulo.get('parcelas') or [])} — "
            f"principal {formatar_moeda_br(valores['valor_pago'])}, "
            f"juros {formatar_moeda_br(valores['juros'])}, multa {formatar_moeda_br(valores['multa'])}, "
            f"desconto {formatar_moeda_br(valores['desconto'])}."
        )
        item = _montar_item_baixa(
            titulo,
            parcela,
            dados_baixa,
            len(titulo.get("parcelas") or []),
            usuario.email,
            chave,
            "baixa",
            detalhes,
        )
        resultados = _executar_baixas(db, [item])
        if not resultados:
            raise HTTPException(status_code=500, detail="Falha ao gravar baixa.")
        resultado = resultados[0]
        baixa_id = resultado.get("baixa_id") or resultado.get("id")
        if resultado.get("existente"):
            response.status_code = 200
        return _baixa_resposta(db, baixa_id)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao criar baixa")
        raise HTTPException(status_code=500, detail="Erro ao criar baixa") from None
