"""Módulo de Manutenção.

Controle da frota de veículos: cadastro (modelo e placa), acompanhamento
individual de manutenções (o que foi feito, data e oficina), checklist de
equipamentos por veículo (macaco, estepe, triângulo, etc.) e documentos de
cada veículo (CRLV, certificado do cronotacógrafo...) com data de validade.

Os arquivos dos documentos são armazenados no Backblaze B2 (bucket privado,
protocolo S3); no banco ficam apenas os metadados e a chave do objeto.
"""

import logging
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from auth import require_permisao
from storage import bucket, get_s3_client
from supabase_client import get_supabase
from utils.date_helpers import STATUS_PROXIMO, STATUS_VENCIDO, status_vencimento
from utils.uploads import ler_upload_limitado, nome_arquivo_seguro, validar_magia_documento

router = APIRouter(dependencies=[Depends(require_permisao("manutencao"))])

logger = logging.getLogger(__name__)

# Tipos de arquivo aceitos para documentos de veículos (PDF ou imagem).
MIMES_PERMITIDOS = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}

TAMANHO_MAXIMO_BYTES = 15 * 1024 * 1024  # 15 MB por arquivo
VALIDADE_PRESIGNED_SEGUNDOS = 15 * 60  # 15 minutos


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class VeiculoCreate(BaseModel):
    modelo: str = Field(..., min_length=2, description="Modelo do veículo")
    placa: str = Field(..., min_length=3, description="Placa do veículo")
    observacao: str | None = None


class VeiculoResponse(VeiculoCreate):
    id: int
    ativo: bool = True
    created_at: str | None = None
    # Resumo das pendências de documentos (CRLV, IPVA, etc.) deste veículo.
    docs_vencidos: int = 0
    docs_proximos_vencimento: int = 0


class ManutencaoCreate(BaseModel):
    veiculo_id: int
    tipo: str = Field(..., min_length=2, description="Tipo de serviço (Manutenção, Troca de pneus...)")
    descricao: str | None = None
    data_servico: str = Field(..., description="Data em que o serviço foi realizado (YYYY-MM-DD)")
    oficina: str | None = None
    valor: float | None = 0.0
    km_odometro: int | None = None
    observacao: str | None = None
    conta_pagar_id: int | None = Field(
        None,
        description="Título de Contas a Pagar que originou este registro (apenas rastreabilidade).",
    )


class ManutencaoResponse(ManutencaoCreate):
    id: int
    created_at: str | None = None
    # Categoria do título de Contas a Pagar vinculado (para filtro/relatório).
    categoria: str | None = None
    veiculo_modelo: str | None = None
    veiculo_placa: str | None = None


class EquipamentoCreate(BaseModel):
    veiculo_id: int
    equipamento: str = Field(..., min_length=1, description="Nome do equipamento")
    quantidade: int | None = 1
    observacao: str | None = None


class EquipamentoResponse(EquipamentoCreate):
    id: int
    ultima_reposicao: str | None = None
    created_at: str | None = None


class EquipamentoReposicaoCreate(BaseModel):
    equipamento_id: int = Field(..., description="ID do equipamento (veiculo_equipamentos)")
    data_reposicao: str = Field(..., description="Data da reposição (YYYY-MM-DD)")
    quantidade: int = Field(1, ge=1, description="Quantidade reposta/substituída")
    observacao: str | None = None


class EquipamentoReposicaoResponse(EquipamentoReposicaoCreate):
    id: int
    veiculo_id: int
    created_at: str | None = None


class VeiculoDocumentoResponse(BaseModel):
    id: int
    veiculo_id: int
    tipo: str
    nome_original: str
    tamanho_bytes: int
    mime_type: str
    bucket_key: str
    data_validade: str | None = None
    observacao: str | None = None
    created_at: str | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _normalizar_placa(placa: str) -> str:
    """Remove máscara e normaliza a placa em maiúsculas (ex.: 'abc-1d23' -> 'ABC1D23')."""
    return re.sub(r"[^A-Za-z0-9]", "", placa).upper()


def _veiculo_existe(db, veiculo_id: int) -> bool:
    resp = db.table("veiculos").select("id").eq("id", veiculo_id).eq("ativo", True).execute()
    return bool(resp.data)


def _conta_pagar_existe(db, conta_pagar_id: int) -> bool:
    """Título de Contas a Pagar existente e ainda não cancelado."""
    resp = (
        db.table("contas_pagar")
        .select("id, ativo")
        .eq("id", conta_pagar_id)
        .limit(1)
        .execute()
    )
    if not resp.data:
        return False
    return resp.data[0].get("ativo", True) is not False


def _enriquecer_manutencoes(db, dados: list[dict], incluir_veiculo: bool = False) -> list[dict]:
    """Anexa a categoria do título de origem e (opcionalmente) os dados do veículo."""
    if not dados:
        return []
    conta_ids = sorted({m.get("conta_pagar_id") for m in dados if m.get("conta_pagar_id") is not None})
    categorias: dict[int, str | None] = {}
    if conta_ids:
        for titulo in (
            db.table("contas_pagar")
            .select("id, categoria")
            .in_("id", conta_ids)
            .execute()
            .data
            or []
        ):
            categorias[titulo["id"]] = titulo.get("categoria")
    veiculos: dict[int, dict] = {}
    if incluir_veiculo:
        veiculo_ids = sorted({m.get("veiculo_id") for m in dados if m.get("veiculo_id") is not None})
        if veiculo_ids:
            for veiculo in (
                db.table("veiculos")
                .select("id, modelo, placa")
                .in_("id", veiculo_ids)
                .execute()
                .data
                or []
            ):
                veiculos[veiculo["id"]] = veiculo
    resultado = []
    for manut in dados:
        veiculo = veiculos.get(manut.get("veiculo_id")) or {}
        resultado.append(
            {
                **manut,
                "categoria": categorias.get(manut.get("conta_pagar_id")),
                "veiculo_modelo": veiculo.get("modelo"),
                "veiculo_placa": veiculo.get("placa"),
            }
        )
    return resultado


def _placa_duplicada(db, placa: str, ignorar_id: int | None = None) -> bool:
    placa_norm = _normalizar_placa(placa)
    resp = db.table("veiculos").select("id", "placa").eq("ativo", True).execute()
    for v in resp.data:
        if v["id"] == ignorar_id:
            continue
        if _normalizar_placa(v.get("placa", "")) == placa_norm:
            return True
    return False


def _remover_objeto(s3, chave: str) -> None:
    """Remove um objeto do bucket ignorando erro de objeto inexistente."""
    try:
        s3.delete_object(Bucket=bucket(), Key=chave)
    except Exception:
        logger.exception("Erro ao remover objeto %s do B2", chave)


def _pendencias_documentos(db, veiculo_ids: list[int]) -> dict:
    """Conta documentos vencidos/próximos do vencimento por veículo.

    Retorna {veiculo_id: {"vencidos": int, "proximos": int}} considerando apenas
    documentos com data_validade preenchida.
    """
    resumo = {}
    if not veiculo_ids:
        return resumo
    try:
        docs = db.table("veiculo_documentos").select("veiculo_id, data_validade").execute().data
    except Exception:
        logger.warning("Não foi possível carregar pendências de documentos", exc_info=True)
        return resumo
    ids = set(veiculo_ids)
    for doc in docs:
        if doc.get("veiculo_id") not in ids:
            continue
        status = status_vencimento(doc.get("data_validade"))
        if status not in (STATUS_VENCIDO, STATUS_PROXIMO):
            continue
        item = resumo.setdefault(doc["veiculo_id"], {"vencidos": 0, "proximos": 0})
        if status == STATUS_VENCIDO:
            item["vencidos"] += 1
        else:
            item["proximos"] += 1
    return resumo


def _com_url(meta: dict) -> dict:
    """Adiciona a presigned URL temporária aos metadados."""
    s3 = get_s3_client()
    url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket(), "Key": meta["bucket_key"]},
        ExpiresIn=VALIDADE_PRESIGNED_SEGUNDOS,
    )
    return {
        **meta,
        "url_temporaria": url,
        "validade_segundos": VALIDADE_PRESIGNED_SEGUNDOS,
    }


# ---------------------------------------------------------------------------
# Veículos
# ---------------------------------------------------------------------------
@router.get("/veiculos", response_model=list[VeiculoResponse])
def listar_veiculos(
    busca: str | None = Query(None, description="Termo de busca (modelo ou placa)"),
    db=Depends(get_supabase),
):
    """Lista os veículos ativos. Filtra por modelo ou placa se houver busca."""
    try:
        dados = db.table("veiculos").select("*").eq("ativo", True).execute().data
        if busca:
            termo = busca.strip().lower()
            dados = [
                v
                for v in dados
                if termo in str(v.get("modelo", "")).lower() or termo in str(v.get("placa", "")).lower()
            ]
        dados.sort(key=lambda v: str(v.get("modelo", "")).lower())
        pendencias = _pendencias_documentos(db, [v["id"] for v in dados])
        for v in dados:
            p = pendencias.get(v["id"], {})
            v["docs_vencidos"] = p.get("vencidos", 0)
            v["docs_proximos_vencimento"] = p.get("proximos", 0)
        return dados
    except Exception:
        logger.exception("Erro ao listar veículos")
        raise HTTPException(status_code=500, detail="Erro ao listar veículos") from None


@router.get("/veiculos/{veiculo_id}", response_model=VeiculoResponse)
def buscar_veiculo(veiculo_id: int, db=Depends(get_supabase)):
    """Busca os detalhes de um veículo específico pelo ID."""
    try:
        resp = db.table("veiculos").select("*").eq("id", veiculo_id).execute()
        if not resp.data:
            raise HTTPException(status_code=404, detail="Veículo não encontrado")
        return resp.data[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao buscar veículo")
        raise HTTPException(status_code=500, detail="Erro ao buscar veículo") from None


@router.post("/veiculos", response_model=VeiculoResponse, status_code=201)
def cadastrar_veiculo(veiculo: VeiculoCreate, db=Depends(get_supabase)):
    """Cadastra um novo veículo. Retorna erro se a placa já existir."""
    try:
        if _placa_duplicada(db, veiculo.placa):
            raise HTTPException(status_code=400, detail="Esta placa já está cadastrada para um veículo ativo.")

        data = veiculo.model_dump()
        data["placa"] = _normalizar_placa(veiculo.placa)
        data["ativo"] = True

        # Reativa um veículo excluído (soft delete) com a mesma placa em vez de
        # inserir duplicado, pois a coluna `placa` tem constraint UNIQUE no banco.
        inativo = db.table("veiculos").select("id").eq("placa", data["placa"]).eq("ativo", False).execute()
        if inativo.data:
            vid = inativo.data[0]["id"]
            resp = db.table("veiculos").update(data).eq("id", vid).execute()
            if not resp.data:
                raise HTTPException(status_code=500, detail="Falha ao criar veículo.")
            return resp.data[0]

        resp = db.table("veiculos").insert(data).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao criar veículo.")
        return resp.data[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao cadastrar veículo")
        raise HTTPException(status_code=500, detail="Erro ao cadastrar veículo") from None


@router.put("/veiculos/{veiculo_id}", response_model=VeiculoResponse)
def atualizar_veiculo(veiculo_id: int, veiculo: VeiculoCreate, db=Depends(get_supabase)):
    """Atualiza as informações de um veículo existente."""
    try:
        check = db.table("veiculos").select("id").eq("id", veiculo_id).execute()
        if not check.data:
            raise HTTPException(status_code=404, detail="Veículo não encontrado")

        if _placa_duplicada(db, veiculo.placa, ignorar_id=veiculo_id):
            raise HTTPException(status_code=400, detail="Esta placa já está cadastrada para outro veículo ativo.")

        data = veiculo.model_dump()
        data["placa"] = _normalizar_placa(veiculo.placa)
        resp = db.table("veiculos").update(data).eq("id", veiculo_id).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao atualizar veículo.")
        return resp.data[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao atualizar veículo")
        raise HTTPException(status_code=500, detail="Erro ao atualizar veículo") from None


@router.delete("/veiculos/{veiculo_id}")
def excluir_veiculo(veiculo_id: int, db=Depends(get_supabase)):
    """Realiza exclusão lógica (soft delete) do veículo, marcando 'ativo' como falso."""
    try:
        check = db.table("veiculos").select("id").eq("id", veiculo_id).execute()
        if not check.data:
            raise HTTPException(status_code=404, detail="Veículo não encontrado")

        db.table("veiculos").update({"ativo": False}).eq("id", veiculo_id).execute()
        return {"success": True, "message": "Veículo excluído com sucesso."}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao excluir veículo")
        raise HTTPException(status_code=500, detail="Erro ao excluir veículo") from None


# ---------------------------------------------------------------------------
# Manutenções
# ---------------------------------------------------------------------------
@router.get("/veiculos/{veiculo_id}/manutencoes", response_model=list[ManutencaoResponse])
def listar_manutencoes(veiculo_id: int, db=Depends(get_supabase)):
    """Lista o histórico de manutenções de um veículo (mais recentes primeiro)."""
    try:
        if not _veiculo_existe(db, veiculo_id):
            raise HTTPException(status_code=404, detail="Veículo não encontrado")
        dados = db.table("manutencoes").select("*").eq("veiculo_id", veiculo_id).execute().data
        dados.sort(key=lambda m: str(m.get("data_servico", "")), reverse=True)
        return _enriquecer_manutencoes(db, dados, incluir_veiculo=True)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao listar manutenções")
        raise HTTPException(status_code=500, detail="Erro ao listar manutenções") from None


@router.get("/manutencoes", response_model=list[ManutencaoResponse])
def listar_manutencoes_vinculadas(
    conta_pagar_id: int = Query(..., description="ID do título de Contas a Pagar"),
    db=Depends(get_supabase),
):
    """Lista as manutenções vinculadas a um título de Contas a Pagar."""
    try:
        dados = (
            db.table("manutencoes")
            .select("*")
            .eq("conta_pagar_id", conta_pagar_id)
            .execute()
            .data
            or []
        )
        dados.sort(key=lambda m: str(m.get("data_servico", "")), reverse=True)
        return _enriquecer_manutencoes(db, dados, incluir_veiculo=True)
    except Exception:
        logger.exception("Erro ao listar manutenções vinculadas")
        raise HTTPException(status_code=500, detail="Erro ao listar manutenções vinculadas") from None


@router.post("/manutencoes", response_model=ManutencaoResponse, status_code=201)
def cadastrar_manutencao(manut: ManutencaoCreate, db=Depends(get_supabase)):
    """Registra uma manutenção em um veículo."""
    try:
        if not _veiculo_existe(db, manut.veiculo_id):
            raise HTTPException(status_code=404, detail="Veículo não encontrado")
        if manut.conta_pagar_id is not None and not _conta_pagar_existe(db, manut.conta_pagar_id):
            raise HTTPException(status_code=404, detail="Título de contas a pagar não encontrado.")
        data = manut.model_dump()
        resp = db.table("manutencoes").insert(data).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao registrar manutenção.")
        return _enriquecer_manutencoes(db, resp.data, incluir_veiculo=True)[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao registrar manutenção")
        raise HTTPException(status_code=500, detail="Erro ao registrar manutenção") from None


@router.put("/manutencoes/{registro_id}", response_model=ManutencaoResponse)
def atualizar_manutencao(registro_id: int, manut: ManutencaoCreate, db=Depends(get_supabase)):
    """Atualiza uma manutenção existente."""
    try:
        check = db.table("manutencoes").select("id").eq("id", registro_id).execute()
        if not check.data:
            raise HTTPException(status_code=404, detail="Manutenção não encontrada")
        if not _veiculo_existe(db, manut.veiculo_id):
            raise HTTPException(status_code=404, detail="Veículo não encontrado")
        if (
            "conta_pagar_id" in manut.model_fields_set
            and manut.conta_pagar_id is not None
            and not _conta_pagar_existe(db, manut.conta_pagar_id)
        ):
            raise HTTPException(status_code=404, detail="Título de contas a pagar não encontrado.")

        # exclude_unset preserva o vínculo com Contas a Pagar quando o campo
        # não é enviado (ex.: edição feita pela tela de Manutenção).
        data = manut.model_dump(exclude_unset=True)
        resp = db.table("manutencoes").update(data).eq("id", registro_id).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao atualizar manutenção.")
        return _enriquecer_manutencoes(db, resp.data, incluir_veiculo=True)[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao atualizar manutenção")
        raise HTTPException(status_code=500, detail="Erro ao atualizar manutenção") from None


@router.delete("/manutencoes/{registro_id}")
def excluir_manutencao(registro_id: int, db=Depends(get_supabase)):
    """Exclui uma manutenção."""
    try:
        check = db.table("manutencoes").select("id").eq("id", registro_id).execute()
        if not check.data:
            raise HTTPException(status_code=404, detail="Manutenção não encontrada")
        db.table("manutencoes").delete().eq("id", registro_id).execute()
        return {"success": True, "message": "Manutenção excluída com sucesso."}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao excluir manutenção")
        raise HTTPException(status_code=500, detail="Erro ao excluir manutenção") from None


# ---------------------------------------------------------------------------
# Equipamentos (checklist por veículo)
# ---------------------------------------------------------------------------
@router.get("/veiculos/{veiculo_id}/equipamentos", response_model=list[EquipamentoResponse])
def listar_equipamentos(veiculo_id: int, db=Depends(get_supabase)):
    """Lista os equipamentos/checklist de um veículo, com a data da última reposição."""
    try:
        if not _veiculo_existe(db, veiculo_id):
            raise HTTPException(status_code=404, detail="Veículo não encontrado")
        dados = db.table("veiculo_equipamentos").select("*").eq("veiculo_id", veiculo_id).execute().data

        # Data da última reposição por equipamento (maior data no histórico).
        ultimas = {}
        try:
            repos = (
                db.table("equipamento_reposicoes")
                .select("equipamento_id", "data_reposicao")
                .eq("veiculo_id", veiculo_id)
                .execute()
                .data
            )
            for r in repos:
                eid = r["equipamento_id"]
                data = r.get("data_reposicao", "")
                if eid not in ultimas or data > ultimas[eid]:
                    ultimas[eid] = data
        except Exception:
            logger.warning("equipamento_reposicoes indisponível; sem última reposição", exc_info=True)
            ultimas = {}

        for e in dados:
            e["ultima_reposicao"] = ultimas.get(e["id"])

        dados.sort(key=lambda e: str(e.get("equipamento", "")).lower())
        return dados
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao listar equipamentos")
        raise HTTPException(status_code=500, detail="Erro ao listar equipamentos") from None


@router.post("/equipamentos", response_model=EquipamentoResponse, status_code=201)
def cadastrar_equipamento(equip: EquipamentoCreate, db=Depends(get_supabase)):
    """Vincula um equipamento a um veículo."""
    try:
        if not _veiculo_existe(db, equip.veiculo_id):
            raise HTTPException(status_code=404, detail="Veículo não encontrado")
        data = equip.model_dump()
        resp = db.table("veiculo_equipamentos").insert(data).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao cadastrar equipamento.")
        return resp.data[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao cadastrar equipamento")
        raise HTTPException(status_code=500, detail="Erro ao cadastrar equipamento") from None


@router.put("/equipamentos/{registro_id}", response_model=EquipamentoResponse)
def atualizar_equipamento(registro_id: int, equip: EquipamentoCreate, db=Depends(get_supabase)):
    """Atualiza um equipamento de um veículo."""
    try:
        check = db.table("veiculo_equipamentos").select("id").eq("id", registro_id).execute()
        if not check.data:
            raise HTTPException(status_code=404, detail="Equipamento não encontrado")
        if not _veiculo_existe(db, equip.veiculo_id):
            raise HTTPException(status_code=404, detail="Veículo não encontrado")

        data = equip.model_dump()
        resp = db.table("veiculo_equipamentos").update(data).eq("id", registro_id).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao atualizar equipamento.")
        return resp.data[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao atualizar equipamento")
        raise HTTPException(status_code=500, detail="Erro ao atualizar equipamento") from None


@router.delete("/equipamentos/{registro_id}")
def excluir_equipamento(registro_id: int, db=Depends(get_supabase)):
    """Exclui um equipamento do veículo."""
    try:
        check = db.table("veiculo_equipamentos").select("id").eq("id", registro_id).execute()
        if not check.data:
            raise HTTPException(status_code=404, detail="Equipamento não encontrado")
        db.table("veiculo_equipamentos").delete().eq("id", registro_id).execute()
        return {"success": True, "message": "Equipamento excluído com sucesso."}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao excluir equipamento")
        raise HTTPException(status_code=500, detail="Erro ao excluir equipamento") from None


# ---------------------------------------------------------------------------
# Reposições de equipamentos (histórico por equipamento)
# ---------------------------------------------------------------------------
@router.get("/equipamentos/{registro_id}/reposicoes", response_model=list[EquipamentoReposicaoResponse])
def listar_reposicoes(registro_id: int, db=Depends(get_supabase)):
    """Lista o histórico de reposições/substituições de um equipamento (mais recentes primeiro)."""
    try:
        check = db.table("veiculo_equipamentos").select("id").eq("id", registro_id).execute()
        if not check.data:
            raise HTTPException(status_code=404, detail="Equipamento não encontrado")
        dados = db.table("equipamento_reposicoes").select("*").eq("equipamento_id", registro_id).execute().data
        dados.sort(key=lambda r: str(r.get("data_reposicao", "")), reverse=True)
        return dados
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao listar reposições")
        raise HTTPException(status_code=500, detail="Erro ao listar reposições") from None


@router.post("/equipamentos/reposicoes", response_model=EquipamentoReposicaoResponse, status_code=201)
def registrar_reposicao(rep: EquipamentoReposicaoCreate, db=Depends(get_supabase)):
    """Registra uma reposição/substituição de equipamento."""
    try:
        check = db.table("veiculo_equipamentos").select("id", "veiculo_id").eq("id", rep.equipamento_id).execute()
        if not check.data:
            raise HTTPException(status_code=404, detail="Equipamento não encontrado")

        data = rep.model_dump()
        data["veiculo_id"] = check.data[0]["veiculo_id"]
        resp = db.table("equipamento_reposicoes").insert(data).execute()
        if not resp.data:
            raise HTTPException(status_code=500, detail="Falha ao registrar reposição.")
        return resp.data[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao registrar reposição")
        raise HTTPException(status_code=500, detail="Erro ao registrar reposição") from None


@router.delete("/equipamentos/reposicoes/{reposicao_id}")
def excluir_reposicao(reposicao_id: int, db=Depends(get_supabase)):
    """Exclui uma reposição do histórico do equipamento."""
    try:
        check = db.table("equipamento_reposicoes").select("id").eq("id", reposicao_id).execute()
        if not check.data:
            raise HTTPException(status_code=404, detail="Reposição não encontrada")
        db.table("equipamento_reposicoes").delete().eq("id", reposicao_id).execute()
        return {"success": True, "message": "Reposição excluída com sucesso."}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao excluir reposição")
        raise HTTPException(status_code=500, detail="Erro ao excluir reposição") from None


# ---------------------------------------------------------------------------
# Documentos de veículos (CRLV, cronotacógrafo, etc.)
# ---------------------------------------------------------------------------
@router.get("/veiculos/{veiculo_id}/documentos", response_model=list[VeiculoDocumentoResponse])
def listar_documentos_veiculo(veiculo_id: int, db=Depends(get_supabase)):
    """Lista os documentos anexados a um veículo (mais recentes primeiro)."""
    try:
        if not _veiculo_existe(db, veiculo_id):
            raise HTTPException(status_code=404, detail="Veículo não encontrado")
        dados = db.table("veiculo_documentos").select("*").eq("veiculo_id", veiculo_id).execute().data
        dados.sort(key=lambda d: str(d.get("created_at", "")), reverse=True)
        return dados
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao listar documentos do veículo")
        raise HTTPException(status_code=500, detail="Erro ao listar documentos do veículo") from None


@router.post("/veiculos/{veiculo_id}/documentos", response_model=VeiculoDocumentoResponse, status_code=201)
def cadastrar_documento_veiculo(
    veiculo_id: int,
    arquivo: UploadFile = File(...),
    tipo: str = Form(..., min_length=2, description="Tipo do documento (ex.: CRLV, Certificado do Cronotacógrafo)"),
    data_validade: str | None = Form(None, description="Data de validade (YYYY-MM-DD)"),
    observacao: str | None = Form(None, description="Observação sobre o documento"),
    db=Depends(get_supabase),
):
    """Anexa um documento ao veículo e salva o arquivo no bucket privado (B2).

    Endpoint SÍNCRONO (def): a leitura do arquivo e o upload bloqueante ao B2
    rodam no threadpool do FastAPI, sem travar o event loop.
    """
    try:
        if not _veiculo_existe(db, veiculo_id):
            raise HTTPException(status_code=404, detail="Veículo não encontrado")

        mime = (arquivo.content_type or "").lower()
        extensao = MIMES_PERMITIDOS.get(mime)
        if extensao is None:
            raise HTTPException(
                status_code=400,
                detail="Tipo de arquivo não permitido. Envie PDF, JPG, PNG ou WEBP.",
            )

        conteudo = ler_upload_limitado(
            arquivo,
            TAMANHO_MAXIMO_BYTES,
            mensagem_limite="Arquivo excede o limite de 15 MB.",
        )
        validar_magia_documento(mime, conteudo)

        s3 = get_s3_client()

        # Chave única no bucket: documentos/veiculos/<id>/<uuid>.<ext>
        bucket_key = f"documentos/veiculos/{veiculo_id}/{uuid.uuid4().hex}{extensao}"

        s3.put_object(
            Bucket=bucket(),
            Key=bucket_key,
            Body=conteudo,
            ContentType=mime,
        )

        response = (
            db.table("veiculo_documentos")
            .insert(
                {
                    "veiculo_id": veiculo_id,
                    "tipo": tipo.strip(),
                    "nome_original": nome_arquivo_seguro(arquivo.filename),
                    "tamanho_bytes": len(conteudo),
                    "mime_type": mime,
                    "bucket_key": bucket_key,
                    "data_validade": data_validade or None,
                    "observacao": observacao or None,
                }
            )
            .execute()
        )

        if not response.data:
            # Rollback: remove o objeto enviado para não deixar arquivo órfão.
            _remover_objeto(s3, bucket_key)
            raise HTTPException(status_code=500, detail="Falha ao salvar metadados do documento.")

        return response.data[0]
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao cadastrar documento do veículo %s", veiculo_id)
        raise HTTPException(status_code=500, detail="Erro ao cadastrar documento do veículo") from None


@router.get("/documentos/{documento_id}")
def obter_documento_veiculo(documento_id: int, db=Depends(get_supabase)):
    """Retorna os metadados do documento e uma presigned URL de 15 minutos."""
    try:
        resp = db.table("veiculo_documentos").select("*").eq("id", documento_id).execute()
        if not resp.data:
            raise HTTPException(status_code=404, detail="Documento não encontrado")
        return _com_url(resp.data[0])
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao gerar URL do documento %s", documento_id)
        raise HTTPException(status_code=500, detail="Erro ao obter documento do veículo") from None


@router.delete("/documentos/{documento_id}")
def excluir_documento_veiculo(documento_id: int, db=Depends(get_supabase)):
    """Remove o documento do bucket e o registro de metadados."""
    try:
        resp = db.table("veiculo_documentos").select("*").eq("id", documento_id).execute()
        if not resp.data:
            raise HTTPException(status_code=404, detail="Documento não encontrado")

        _remover_objeto(get_s3_client(), resp.data[0]["bucket_key"])
        db.table("veiculo_documentos").delete().eq("id", documento_id).execute()
        return {"success": True, "message": "Documento excluído com sucesso."}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Erro ao excluir documento %s", documento_id)
        raise HTTPException(status_code=500, detail="Erro ao excluir documento do veículo") from None
