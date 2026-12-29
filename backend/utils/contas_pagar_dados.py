from collections.abc import Iterable
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from utils.date_helpers import agora_fuso_brasil, em_fuso_brasil
from utils.date_helpers import parse_data as _parse_data_base
from utils.documentos_financeiros import normalizar_texto
from utils.paginacao import em_lotes, ler_paginado

CENT = Decimal("0.01")
ZERO = Decimal("0")


def hoje_brasil() -> date:
    return agora_fuso_brasil().date()


def decimal_valor(valor) -> Decimal:
    if valor is None or valor == "":
        return ZERO
    try:
        return Decimal(str(valor))
    except Exception:
        return ZERO


def arredondar(valor) -> Decimal:
    return decimal_valor(valor).quantize(CENT, rounding=ROUND_HALF_UP)


def float_moeda(valor) -> float:
    return float(arredondar(valor))


def parse_data(valor) -> date | None:
    return _parse_data_base(valor)


def data_local(valor) -> date | None:
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return em_fuso_brasil(valor).date() if em_fuso_brasil(valor) else valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    if len(texto) == 10:
        return parse_data(texto)
    dt = em_fuso_brasil(texto)
    return dt.date() if dt else parse_data(texto[:10])


def _valor_baixa(baixa: dict) -> dict:
    valor_pago = arredondar(baixa.get("valor_pago"))
    juros = arredondar(baixa.get("juros"))
    multa = arredondar(baixa.get("multa"))
    desconto = arredondar(baixa.get("desconto"))
    desembolso = arredondar(valor_pago + juros + multa)
    resultado = dict(baixa)
    resultado.update(
        {
            "valor_pago": float(valor_pago),
            "juros": float(juros),
            "multa": float(multa),
            "desconto": float(desconto),
            "desembolso": float(desembolso),
        }
    )
    return resultado


def enriquecer_titulo(titulo: dict, parcelas: list[dict], baixas: list[dict], hoje: date | None = None) -> dict:
    hoje = hoje or hoje_brasil()
    baixas_por_parcela: dict[int, list[dict]] = {}
    for baixa in baixas:
        baixas_por_parcela.setdefault(baixa.get("parcela_id"), []).append(_valor_baixa(baixa))

    parcelas_ordenadas = sorted(parcelas, key=lambda p: (p.get("numero") or 0, p.get("id") or 0))
    total_parcelas = len(parcelas_ordenadas)
    parcelas_enriquecidas = []
    baixas_flat = []
    total_pago = ZERO
    total_desconto_baixas = ZERO
    total_juros = ZERO
    total_multa = ZERO
    saldo_total = ZERO
    tem_baixa = False
    tem_aberta_vencida = False
    maior_atraso = 0
    proximo_vencimento: date | None = None

    for indice, parcela in enumerate(parcelas_ordenadas, start=1):
        baixas_parcela = sorted(
            baixas_por_parcela.get(parcela.get("id"), []),
            key=lambda b: (str(b.get("data_pagamento") or ""), b.get("id") or 0),
        )
        valor_parcela = arredondar(parcela.get("valor"))
        pago_parcela = ZERO
        desconto_parcela = ZERO
        juros_parcela = ZERO
        multa_parcela = ZERO
        for baixa in baixas_parcela:
            pago_parcela += decimal_valor(baixa.get("valor_pago"))
            desconto_parcela += decimal_valor(baixa.get("desconto"))
            juros_parcela += decimal_valor(baixa.get("juros"))
            multa_parcela += decimal_valor(baixa.get("multa"))
        saldo_parcela = arredondar(valor_parcela - pago_parcela - desconto_parcela)
        if saldo_parcela < 0:
            saldo_parcela = ZERO
        vencimento = parse_data(parcela.get("data_vencimento"))
        dias_atraso = 0
        dias_para_vencer = 0
        situacao = "Aberta"
        if saldo_parcela > ZERO:
            if vencimento and vencimento < hoje:
                dias_atraso = (hoje - vencimento).days
                tem_aberta_vencida = True
                maior_atraso = max(maior_atraso, dias_atraso)
                situacao = "Vencida"
            elif vencimento and vencimento == hoje:
                situacao = "Vence hoje"
            if vencimento and vencimento >= hoje:
                dias_para_vencer = (vencimento - hoje).days
                if proximo_vencimento is None or vencimento < proximo_vencimento:
                    proximo_vencimento = vencimento
        else:
            situacao = "Paga"

        baixas_parcela_out = []
        for baixa in baixas_parcela:
            tem_baixa = True
            item = dict(baixa)
            item.update(
                {
                    "parcela_numero": parcela.get("numero") or indice,
                    "parcelas_total": total_parcelas,
                    "parcela_data_vencimento": vencimento.isoformat() if vencimento else None,
                }
            )
            baixas_parcela_out.append(item)
            baixas_flat.append(item)
        total_pago += pago_parcela
        total_desconto_baixas += desconto_parcela
        total_juros += juros_parcela
        total_multa += multa_parcela
        saldo_total += saldo_parcela

        parcela_out = dict(parcela)
        parcela_out.update(
            {
                "numero": parcela.get("numero") or indice,
                "data_vencimento": vencimento.isoformat() if vencimento else None,
                "valor": float(valor_parcela),
                "valor_pago": float(arredondar(pago_parcela)),
                "desconto_baixas": float(arredondar(desconto_parcela)),
                "juros": float(arredondar(juros_parcela)),
                "multa": float(arredondar(multa_parcela)),
                "saldo": float(saldo_parcela),
                "situacao": situacao,
                "paga": saldo_parcela <= ZERO,
                "em_atraso": saldo_parcela > ZERO and bool(vencimento and vencimento < hoje),
                "dias_atraso": dias_atraso,
                "dias_para_vencer": dias_para_vencer,
                "baixas": baixas_parcela_out,
            }
        )
        parcelas_enriquecidas.append(parcela_out)

    saldo_total = arredondar(saldo_total)
    ativo = titulo.get("ativo", True) is not False
    if not ativo:
        status = "Cancelado"
    elif saldo_total <= ZERO:
        status = "Pago"
    elif tem_baixa:
        status = "Parcial"
    elif tem_aberta_vencida:
        status = "Vencido"
    else:
        status = "Aberto"

    data_vencimento = parse_data(titulo.get("data_vencimento"))
    if data_vencimento is None and parcelas_enriquecidas:
        data_vencimento = parse_data(parcelas_enriquecidas[0].get("data_vencimento"))

    enriquecido = dict(titulo)
    enriquecido.update(
        {
            "valor_total": float(arredondar(titulo.get("valor_total"))),
            "desconto": float(arredondar(titulo.get("desconto"))),
            "data_vencimento": data_vencimento.isoformat() if data_vencimento else None,
            "data_emissao": parse_data(titulo.get("data_emissao")).isoformat()
            if parse_data(titulo.get("data_emissao"))
            else titulo.get("data_emissao"),
            "parcelas": parcelas_enriquecidas,
            "baixas": baixas_flat,
            "quantidade_parcelas": total_parcelas,
            "parcelas_pagas": sum(1 for p in parcelas_enriquecidas if p["paga"]),
            "saldo": float(saldo_total),
            "total_pago": float(arredondar(total_pago)),
            "total_desconto_baixas": float(arredondar(total_desconto_baixas)),
            "total_juros": float(arredondar(total_juros)),
            "total_multa": float(arredondar(total_multa)),
            "total_desembolso": float(arredondar(total_pago + total_juros + total_multa)),
            "status": status,
            "em_atraso": ativo and tem_aberta_vencida,
            "maior_atraso": maior_atraso if ativo else 0,
            "proximo_vencimento": proximo_vencimento.isoformat() if proximo_vencimento else None,
            "tem_baixas": tem_baixa,
        }
    )
    return enriquecido


def carregar_relacionados(db, conta_ids: list[int]) -> tuple[dict[int, list[dict]], dict[int, list[dict]]]:
    parcelas_por_conta: dict[int, list[dict]] = {}
    baixas_por_conta: dict[int, list[dict]] = {}
    if not conta_ids:
        return parcelas_por_conta, baixas_por_conta
    for lote in em_lotes(list(dict.fromkeys(conta_ids))):
        parcelas = ler_paginado(db.table("contas_pagar_parcelas").select("*").in_("conta_id", lote))
        for parcela in parcelas:
            parcelas_por_conta.setdefault(parcela.get("conta_id"), []).append(parcela)
        baixas = ler_paginado(db.table("contas_pagar_baixas").select("*").in_("conta_id", lote))
        for baixa in baixas:
            baixas_por_conta.setdefault(baixa.get("conta_id"), []).append(baixa)
    return parcelas_por_conta, baixas_por_conta


def _casa_busca(titulo: dict, termo: str) -> bool:
    alvo = normalizar_texto(termo)
    if not alvo:
        return True
    campos = [
        titulo.get("codigo"),
        titulo.get("descricao"),
        titulo.get("numero_nf"),
        titulo.get("fornecedor_nome"),
        titulo.get("cnpj"),
        titulo.get("categoria"),
    ]
    return any(alvo in normalizar_texto(campo) for campo in campos)


def normalizar_categorias(valor) -> set[str]:
    """Normaliza uma categoria única ou uma lista de categorias para comparação."""
    if not valor:
        return set()
    valores = [valor] if isinstance(valor, str) else list(valor)
    return {normalizar_texto(v) for v in valores if v is not None and str(v).strip()}


def carregar_titulos(
    db,
    *,
    ativo: bool | None = True,
    fornecedor_id: int | None = None,
    categoria: str | list[str] | None = None,
    tipo_documento: str | None = None,
    busca: str | None = None,
    vencimento_de: date | None = None,
    vencimento_ate: date | None = None,
    hoje: date | None = None,
    enriquecer: bool = True,
) -> list[dict]:
    query = db.table("contas_pagar").select("*")
    if ativo is not None:
        query = query.eq("ativo", ativo)
    titulos = ler_paginado(query)
    if not titulos:
        return []

    filtrados = []
    categorias_norm = normalizar_categorias(categoria)
    tipo_norm = normalizar_texto(tipo_documento) if tipo_documento else None
    for titulo in titulos:
        if fornecedor_id is not None and titulo.get("fornecedor_id") != fornecedor_id:
            continue
        if categorias_norm and normalizar_texto(titulo.get("categoria")) not in categorias_norm:
            continue
        if tipo_norm and normalizar_texto(titulo.get("tipo_documento")) != tipo_norm:
            continue
        if busca and not _casa_busca(titulo, busca):
            continue
        data_venc = parse_data(titulo.get("data_vencimento"))
        if vencimento_de and (data_venc is None or data_venc < vencimento_de):
            continue
        if vencimento_ate and (data_venc is None or data_venc > vencimento_ate):
            continue
        filtrados.append(titulo)

    if not enriquecer:
        return filtrados

    hoje = hoje or hoje_brasil()
    parcelas_por_conta, baixas_por_conta = carregar_relacionados(db, [t.get("id") for t in filtrados])
    enriquecidos = [
        enriquecer_titulo(
            titulo,
            parcelas_por_conta.get(titulo.get("id"), []),
            baixas_por_conta.get(titulo.get("id"), []),
            hoje,
        )
        for titulo in filtrados
    ]
    enriquecidos.sort(key=lambda t: (t.get("data_vencimento") or "9999-12-31", t.get("codigo") or "", t.get("id") or 0))
    return enriquecidos


def carregar_titulo_por_id(db, conta_id: int, hoje: date | None = None) -> dict | None:
    resp = db.table("contas_pagar").select("*").eq("id", conta_id).limit(1).execute()
    if not resp.data:
        return None
    titulo = resp.data[0]
    parcelas_por_conta, baixas_por_conta = carregar_relacionados(db, [conta_id])
    return enriquecer_titulo(
        titulo,
        parcelas_por_conta.get(conta_id, []),
        baixas_por_conta.get(conta_id, []),
        hoje or hoje_brasil(),
    )


def carregar_fornecedores(db) -> list[dict]:
    return ler_paginado(db.table("fornecedores").select("*"))


def mapa_fornecedores(db) -> dict[int, dict]:
    return {f.get("id"): f for f in carregar_fornecedores(db)}


def nome_fornecedor(item: dict, fornecedores: dict[int, dict]) -> str:
    fornecedor_id = item.get("fornecedor_id")
    if fornecedor_id is not None and fornecedor_id in fornecedores:
        nome = (fornecedores[fornecedor_id] or {}).get("nome")
        if nome:
            return nome
    return item.get("fornecedor_nome") or "Sem fornecedor"


def chave_fornecedor(item: dict) -> tuple:
    fornecedor_id = item.get("fornecedor_id")
    if fornecedor_id is not None:
        return ("id", fornecedor_id)
    nome = normalizar_texto(item.get("fornecedor_nome") or "")
    return ("nome", nome or "sem-fornecedor")


def parcelas_abertas(titulos: Iterable[dict], hoje: date | None = None) -> list[dict]:
    hoje = hoje or hoje_brasil()
    linhas = []
    for titulo in titulos:
        if titulo.get("ativo") is False:
            continue
        total_parcelas = len(titulo.get("parcelas") or [])
        for parcela in titulo.get("parcelas") or []:
            if decimal_valor(parcela.get("saldo")) <= ZERO:
                continue
            vencimento = parse_data(parcela.get("data_vencimento"))
            dias_atraso = 0
            dias_para_vencer = 0
            if vencimento:
                if vencimento < hoje:
                    dias_atraso = (hoje - vencimento).days
                else:
                    dias_para_vencer = (vencimento - hoje).days
            linhas.append(
                {
                    "conta_id": titulo.get("id"),
                    "codigo": titulo.get("codigo"),
                    "fornecedor_id": titulo.get("fornecedor_id"),
                    "fornecedor_nome": titulo.get("fornecedor_nome"),
                    "cnpj": titulo.get("cnpj"),
                    "tipo_documento": titulo.get("tipo_documento"),
                    "numero_nf": titulo.get("numero_nf"),
                    "categoria": titulo.get("categoria"),
                    "data_emissao": titulo.get("data_emissao"),
                    "descricao": titulo.get("descricao"),
                    "parcela_id": parcela.get("id"),
                    "parcela_numero": parcela.get("numero"),
                    "parcelas_total": total_parcelas,
                    "data_vencimento": vencimento,
                    "valor_parcela": float(arredondar(parcela.get("valor"))),
                    "valor_pago": parcela.get("valor_pago"),
                    "desconto_baixas": parcela.get("desconto_baixas"),
                    "saldo": float(arredondar(parcela.get("saldo"))),
                    "situacao": parcela.get("situacao"),
                    "dias_atraso": dias_atraso,
                    "dias_para_vencer": dias_para_vencer,
                    "status_titulo": titulo.get("status"),
                    "proximo_vencimento": titulo.get("proximo_vencimento"),
                }
            )
    return linhas


def baixas_detalhadas(titulos: Iterable[dict]) -> list[dict]:
    linhas = []
    for titulo in titulos:
        if titulo.get("ativo") is False:
            continue
        total_parcelas = len(titulo.get("parcelas") or [])
        for baixa in titulo.get("baixas") or []:
            linhas.append(
                {
                    "conta_id": titulo.get("id"),
                    "codigo": titulo.get("codigo"),
                    "fornecedor_id": titulo.get("fornecedor_id"),
                    "fornecedor_nome": titulo.get("fornecedor_nome"),
                    "cnpj": titulo.get("cnpj"),
                    "tipo_documento": baixa.get("tipo_documento") or titulo.get("tipo_documento"),
                    "numero_nf": titulo.get("numero_nf"),
                    "categoria": titulo.get("categoria"),
                    "parcela_id": baixa.get("parcela_id"),
                    "parcela_numero": baixa.get("parcela_numero"),
                    "parcelas_total": total_parcelas,
                    "data_vencimento": parse_data(baixa.get("parcela_data_vencimento")),
                    "data_pagamento": parse_data(baixa.get("data_pagamento")),
                    "valor_pago": float(arredondar(baixa.get("valor_pago"))),
                    "juros": float(arredondar(baixa.get("juros"))),
                    "multa": float(arredondar(baixa.get("multa"))),
                    "desconto": float(arredondar(baixa.get("desconto"))),
                    "desembolso": float(arredondar(baixa.get("desembolso"))),
                    "forma_pagamento": baixa.get("forma_pagamento"),
                    "observacao": baixa.get("observacao"),
                    "comprovante_id": baixa.get("comprovante_id"),
                    "idempotency_key": baixa.get("idempotency_key"),
                    "usuario": baixa.get("usuario"),
                    "baixa_id": baixa.get("id"),
                    "created_at": baixa.get("created_at"),
                }
            )
    return linhas


def somar_moeda(linhas: Iterable[dict], campo: str) -> Decimal:
    total = ZERO
    for linha in linhas:
        total += decimal_valor(linha.get(campo))
    return arredondar(total)


def aging_faixa(dias_atraso: int) -> str:
    if dias_atraso <= 30:
        return "1-30 dias"
    if dias_atraso <= 60:
        return "31-60 dias"
    if dias_atraso <= 90:
        return "61-90 dias"
    return "Acima de 90 dias"


def gerar_proximo_codigo(db, hoje: date | None = None) -> str:
    hoje = hoje or hoje_brasil()
    prefixo = f"CP-{hoje.year}-"
    codigos = ler_paginado(db.table("contas_pagar").select("codigo").like("codigo", f"{prefixo}%"))
    maior = 0
    for registro in codigos:
        codigo = str(registro.get("codigo") or "")
        if not codigo.startswith(prefixo):
            continue
        sufixo = codigo[len(prefixo) :]
        if sufixo.isdigit():
            maior = max(maior, int(sufixo))
    return f"{prefixo}{maior + 1:04d}"


def eh_violacao_unique(exc: Exception) -> bool:
    texto = str(getattr(exc, "message", "") or exc).lower()
    return any(marca in texto for marca in ("23505", "duplicate key", "já existe", "already exists"))
