import calendar
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from utils import contas_pagar_dados as dados
from utils.date_helpers import em_fuso_brasil
from utils.documentos_financeiros import (
    ACOES_HISTORICO,
    FORMAS_PAGAMENTO,
    TIPOS_DOCUMENTO,
    normalizar_texto,
    rotulo_acao,
)
from utils.paginacao import ler_paginado

TIPOS_RELATORIO = (
    "posicao_aberta",
    "contas_a_vencer",
    "contas_vencidas",
    "previsao_saidas",
    "contas_pagas",
    "por_fornecedor",
    "resumo_periodo",
    "recorrencias",
    "auditoria",
)

ROTULOS_FORMAS = {
    "boleto": "Boleto",
    "dda": "DDA",
    "pix": "Pix",
    "ted": "TED",
    "dinheiro": "Dinheiro",
    "cartao": "Cartão",
}

MESES = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}


class ParametroRelatorioError(Exception):
    def __init__(self, mensagem: str, status_code: int = 400):
        super().__init__(mensagem)
        self.status_code = status_code


def _col(chave: str, rotulo: str, largura: float, tipo: str = "texto") -> dict:
    return {"chave": chave, "rotulo": rotulo, "largura": largura, "tipo": tipo}


def _secao(titulo: str, colunas: list[dict], linhas: list[dict], totais: dict | None = None) -> dict:
    return {"titulo": titulo, "colunas": colunas, "linhas": linhas, "totais": totais or {}}


def _resumo(rotulo: str, valor, tipo: str = "moeda") -> dict:
    return {"rotulo": rotulo, "valor": valor, "tipo": tipo}


def _fmt_data_br(valor) -> str:
    if valor is None:
        return "-"
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    d = dados.parse_data(valor)
    if d:
        return d.strftime("%d/%m/%Y")
    return str(valor)


def _fmt_moeda_br(valor) -> str:
    numero = dados.decimal_valor(valor)
    texto = f"{numero:,.2f}"
    return "R$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_datahora_br(valor) -> str:
    if valor is None or valor == "":
        return "-"
    if isinstance(valor, datetime):
        dt = em_fuso_brasil(valor) or valor
        return dt.strftime("%d/%m/%Y %H:%M")
    dt = em_fuso_brasil(str(valor))
    if dt is not None:
        return dt.strftime("%d/%m/%Y %H:%M")
    return str(valor)


def _parse_data_param(valor, nome: str) -> date | None:
    if valor is None or str(valor).strip() == "":
        return None
    texto = str(valor).strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
        raise ParametroRelatorioError(f"{nome} inválida. Use o formato AAAA-MM-DD.", 422)
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise ParametroRelatorioError(f"{nome} inválida. Use o formato AAAA-MM-DD.", 422) from None


def _parse_mes_param(valor) -> str:
    if valor is None or str(valor).strip() == "":
        return dados.hoje_brasil().strftime("%Y-%m")
    texto = str(valor).strip()
    if not re.fullmatch(r"\d{4}-\d{2}", texto):
        raise ParametroRelatorioError("Mês inválido. Use o formato AAAA-MM.", 422)
    ano, mes = int(texto[:4]), int(texto[5:])
    if ano < 1900 or not 1 <= mes <= 12:
        raise ParametroRelatorioError("Mês inválido. Use o formato AAAA-MM.", 422)
    return texto


def _validar_intervalo(de: date, ate: date, nome_de: str = "data inicial", nome_ate: str = "data final") -> None:
    if ate < de:
        raise ParametroRelatorioError(f"A {nome_ate} não pode ser anterior à {nome_de}.")


def _mes_corrente(hoje: date) -> tuple[date, date]:
    ultimo = calendar.monthrange(hoje.year, hoje.month)[1]
    return date(hoje.year, hoje.month, 1), date(hoje.year, hoje.month, ultimo)


def _validar_common(params: dict) -> None:
    tipo = params.get("tipo_documento")
    if tipo and tipo not in TIPOS_DOCUMENTO:
        raise ParametroRelatorioError(
            f"Tipo de documento inválido. Valores válidos: {', '.join(TIPOS_DOCUMENTO)}.",
            422,
        )
    forma = params.get("forma_pagamento")
    if forma and str(forma).strip().lower() not in FORMAS_PAGAMENTO:
        raise ParametroRelatorioError(
            f"Forma de pagamento inválida. Valores válidos: {', '.join(FORMAS_PAGAMENTO)}.",
            422,
        )


def _rotulo_forma(valor) -> str:
    if not valor:
        return "-"
    chave = str(valor).strip().lower()
    return ROTULOS_FORMAS.get(chave, str(valor))


def _tipo_nf(item: dict) -> str:
    tipo = item.get("tipo_documento") or "-"
    nf = (item.get("numero_nf") or "").strip()
    return f"{tipo} {nf}".strip() if nf else tipo


def _parcela_label(item: dict) -> str:
    numero = item.get("parcela_numero") or "-"
    total = item.get("parcelas_total") or "-"
    return f"{numero}/{total}"


def _situacao_aberta(row: dict) -> str:
    if row.get("dias_atraso", 0) > 0:
        return f"Vencido ({row['dias_atraso']} d)"
    if row.get("dias_para_vencer", 0) == 0:
        return "Vence hoje"
    return f"Em {row['dias_para_vencer']} d"


def _filtros_lista(
    params: dict, fornecedores: dict[int, dict], extras: list[tuple[str, str]] | None = None
) -> list[dict]:
    itens: list[tuple[str, str]] = []
    fornecedor_id = params.get("fornecedor_id")
    if fornecedor_id is not None:
        fornecedor = fornecedores.get(fornecedor_id)
        nome = fornecedor.get("nome") if fornecedor else f"Fornecedor #{fornecedor_id}"
        itens.append(("Fornecedor", nome or f"Fornecedor #{fornecedor_id}"))
    categorias = params.get("categoria")
    if categorias:
        lista_categorias = [categorias] if isinstance(categorias, str) else list(categorias)
        nomes = [str(c).strip() for c in lista_categorias if c is not None and str(c).strip()]
        if nomes:
            itens.append(("Categoria", ", ".join(nomes)))
    if params.get("tipo_documento"):
        itens.append(("Tipo de documento", params["tipo_documento"]))
    if params.get("forma_pagamento"):
        itens.append(("Forma de pagamento", _rotulo_forma(params["forma_pagamento"])))
    if extras:
        itens.extend(extras)
    if not itens:
        itens.append(("Filtros", "Nenhum filtro adicional"))
    return [{"rotulo": rotulo, "valor": valor} for rotulo, valor in itens]


def _payload_base(
    tipo: str,
    titulo: str,
    base_data: str,
    params: dict,
    fornecedores: dict[int, dict],
    usuario_email: str,
    extras: list[tuple[str, str]] | None = None,
    orientacao: str = "landscape",
) -> dict:
    return {
        "tipo": tipo,
        "titulo": titulo,
        "subtitulo": "Munaretto & Co. - Contas a Pagar",
        "base_data": base_data,
        "gerado_por": usuario_email or "-",
        "filtros": _filtros_lista(params, fornecedores, extras),
        "resumo": [],
        "notas": [],
        "secoes": [],
        "orientacao": orientacao,
    }


def _titulos_filtrados(db, params: dict, hoje: date, ativo: bool | None = True) -> list[dict]:
    return dados.carregar_titulos(
        db,
        ativo=ativo,
        fornecedor_id=params.get("fornecedor_id"),
        categoria=params.get("categoria"),
        tipo_documento=params.get("tipo_documento"),
        hoje=hoje,
    )


def _agrupar_fornecedor(linhas: list[dict], fornecedores: dict[int, dict]) -> list[tuple[str, list[dict]]]:
    grupos: dict[tuple, dict] = {}
    for linha in linhas:
        chave = dados.chave_fornecedor(linha)
        if chave not in grupos:
            grupos[chave] = {"nome": dados.nome_fornecedor(linha, fornecedores), "linhas": []}
        grupos[chave]["linhas"].append(linha)
    return [(info["nome"], info["linhas"]) for info in grupos.values()]


def _relatorio_posicao_aberta(db, params, fornecedores, usuario_email) -> dict:
    hoje = dados.hoje_brasil()
    titulos = _titulos_filtrados(db, params, hoje)
    rows = dados.parcelas_abertas(titulos, hoje)
    payload = _payload_base(
        "posicao_aberta",
        "Contas a Pagar — Posição em Aberto",
        f"Snapshot de hoje ({_fmt_data_br(hoje)})",
        params,
        fornecedores,
        usuario_email,
    )
    total_aberto = dados.somar_moeda(rows, "saldo")
    vencidas = [r for r in rows if r["dias_atraso"] > 0]
    vence_hoje = [r for r in rows if r["dias_atraso"] == 0 and r["dias_para_vencer"] == 0]
    proximos_7 = [r for r in rows if 0 < r["dias_para_vencer"] <= 7]
    payload["resumo"] = [
        _resumo("Total em aberto", float(total_aberto)),
        _resumo("Parcelas em aberto", len(rows), "inteiro"),
        _resumo("Títulos em aberto", len({r["conta_id"] for r in rows}), "inteiro"),
        _resumo("Valor vencido", float(dados.somar_moeda(vencidas, "saldo"))),
        _resumo("Parcelas vencidas", len(vencidas), "inteiro"),
        _resumo("Vence hoje", float(dados.somar_moeda(vence_hoje, "saldo"))),
        _resumo("Próximos 7 dias", float(dados.somar_moeda(proximos_7, "saldo"))),
    ]

    faixas = ["1-30 dias", "31-60 dias", "61-90 dias", "Acima de 90 dias"]
    aging_rows = []
    for faixa in faixas:
        selecao = [r for r in vencidas if dados.aging_faixa(r["dias_atraso"]) == faixa]
        aging_rows.append(
            {
                "faixa": faixa,
                "parcelas": len(selecao),
                "valor": float(dados.somar_moeda(selecao, "saldo")),
            }
        )
    payload["secoes"].append(
        _secao(
            "AGING — PARCELAS VENCIDAS",
            [
                _col("faixa", "Faixa", 24),
                _col("parcelas", "Parcelas", 14, "inteiro"),
                _col("valor", "Valor vencido", 18, "moeda"),
            ],
            aging_rows,
            {"parcelas": len(vencidas), "valor": float(dados.somar_moeda(vencidas, "saldo"))},
        )
    )

    grupos = []
    for nome, linhas in _agrupar_fornecedor(rows, fornecedores):
        venc = [r for r in linhas if r["dias_atraso"] > 0]
        a_vencer = [r for r in linhas if r["dias_atraso"] == 0]
        grupos.append(
            {
                "fornecedor": nome,
                "parcelas": len(linhas),
                "vencido": float(dados.somar_moeda(venc, "saldo")),
                "a_vencer": float(dados.somar_moeda(a_vencer, "saldo")),
                "saldo": float(dados.somar_moeda(linhas, "saldo")),
            }
        )
    grupos.sort(key=lambda g: (-g["saldo"], normalizar_texto(g["fornecedor"])))
    payload["secoes"].append(
        _secao(
            "POR FORNECEDOR",
            [
                _col("fornecedor", "Fornecedor", 34),
                _col("parcelas", "Parcelas", 12, "inteiro"),
                _col("vencido", "Vencido", 16, "moeda"),
                _col("a_vencer", "A vencer", 16, "moeda"),
                _col("saldo", "Saldo aberto", 16, "moeda"),
            ],
            grupos,
            {
                "parcelas": len(rows),
                "vencido": float(dados.somar_moeda(vencidas, "saldo")),
                "a_vencer": float(dados.somar_moeda([r for r in rows if r["dias_atraso"] == 0], "saldo")),
                "saldo": float(total_aberto),
            },
        )
    )

    detalhe = []
    for row in sorted(rows, key=lambda r: (r["data_vencimento"] or date.max, r["codigo"] or "")):
        detalhe.append(
            {
                "fornecedor": dados.nome_fornecedor(row, fornecedores),
                "codigo": row["codigo"] or "-",
                "tipo_nf": _tipo_nf(row),
                "categoria": row["categoria"] or "-",
                "parcela": _parcela_label(row),
                "vencimento": row["data_vencimento"],
                "situacao": _situacao_aberta(row),
                "valor": row["valor_parcela"],
                "saldo": row["saldo"],
            }
        )
    payload["secoes"].append(
        _secao(
            "DETALHE — PARCELAS EM ABERTO",
            [
                _col("fornecedor", "Fornecedor", 28),
                _col("codigo", "Código", 13),
                _col("tipo_nf", "Tipo/NF", 17),
                _col("categoria", "Categoria", 13),
                _col("parcela", "Parcela", 8),
                _col("vencimento", "Vencimento", 11, "data"),
                _col("situacao", "Situação", 15),
                _col("valor", "Valor", 12, "moeda"),
                _col("saldo", "Saldo", 12, "moeda"),
            ],
            detalhe,
            {"valor": sum(r["valor_parcela"] for r in rows), "saldo": float(total_aberto)},
        )
    )
    payload["notas"] = [
        f"Posição calculada com os dados cadastrados em {_fmt_data_br(hoje)} (fuso de Brasília).",
        "Inclui somente parcelas em aberto de títulos ativos; títulos pagos e cancelados não entram.",
        "Valores em aberto consideram baixas e descontos já registrados.",
    ]
    return payload


def _relatorio_contas_a_vencer(db, params, fornecedores, usuario_email) -> dict:
    hoje = dados.hoje_brasil()
    de = _parse_data_param(params.get("vencimento_de"), "Vencimento inicial")
    ate = _parse_data_param(params.get("vencimento_ate"), "Vencimento final")
    de = de or hoje
    ate = ate or de + timedelta(days=30)
    if de < hoje:
        raise ParametroRelatorioError("A data inicial de vencimento não pode ser anterior a hoje.", 400)
    _validar_intervalo(de, ate, "data inicial", "data final")
    agrupar = params.get("agrupar_por") or "vencimento"
    if agrupar not in ("vencimento", "fornecedor"):
        raise ParametroRelatorioError("Agrupamento inválido. Use 'vencimento' ou 'fornecedor'.", 422)

    titulos = _titulos_filtrados(db, params, hoje)
    rows = [
        r for r in dados.parcelas_abertas(titulos, hoje) if r["data_vencimento"] and de <= r["data_vencimento"] <= ate
    ]
    total = dados.somar_moeda(rows, "saldo")
    payload = _payload_base(
        "contas_a_vencer",
        "Contas a Vencer",
        f"Vencimentos de {_fmt_data_br(de)} a {_fmt_data_br(ate)}",
        params,
        fornecedores,
        usuario_email,
        extras=[
            ("Vencimento de", _fmt_data_br(de)),
            ("Vencimento até", _fmt_data_br(ate)),
            ("Agrupamento", "Vencimento" if agrupar == "vencimento" else "Fornecedor"),
        ],
    )
    vence_hoje = [r for r in rows if r["data_vencimento"] == hoje]
    prox_7 = [r for r in rows if hoje < r["data_vencimento"] <= hoje + timedelta(days=7)]
    payload["resumo"] = [
        _resumo("Total a vencer no período", float(total)),
        _resumo("Parcelas", len(rows), "inteiro"),
        _resumo("Títulos", len({r["conta_id"] for r in rows}), "inteiro"),
        _resumo("Vence hoje", float(dados.somar_moeda(vence_hoje, "saldo"))),
        _resumo("Próximos 7 dias", float(dados.somar_moeda(prox_7, "saldo"))),
    ]

    if agrupar == "vencimento":
        grupos = defaultdict(list)
        for row in rows:
            grupos[row["data_vencimento"]].append(row)
        grupo_rows = [
            {
                "data": dia,
                "parcelas": len(linhas),
                "valor": float(dados.somar_moeda(linhas, "saldo")),
            }
            for dia, linhas in sorted(grupos.items())
        ]
        payload["secoes"].append(
            _secao(
                "POR VENCIMENTO",
                [
                    _col("data", "Vencimento", 20, "data"),
                    _col("parcelas", "Parcelas", 14, "inteiro"),
                    _col("valor", "Valor a vencer", 20, "moeda"),
                ],
                grupo_rows,
                {"parcelas": len(rows), "valor": float(total)},
            )
        )
    else:
        grupo_rows = []
        for nome, linhas in _agrupar_fornecedor(rows, fornecedores):
            grupo_rows.append(
                {
                    "fornecedor": nome,
                    "parcelas": len(linhas),
                    "valor": float(dados.somar_moeda(linhas, "saldo")),
                }
            )
        grupo_rows.sort(key=lambda g: normalizar_texto(g["fornecedor"]))
        payload["secoes"].append(
            _secao(
                "POR FORNECEDOR",
                [
                    _col("fornecedor", "Fornecedor", 38),
                    _col("parcelas", "Parcelas", 14, "inteiro"),
                    _col("valor", "Valor a vencer", 20, "moeda"),
                ],
                grupo_rows,
                {"parcelas": len(rows), "valor": float(total)},
            )
        )

    detalhe = []
    for row in sorted(rows, key=lambda r: (r["data_vencimento"], r["codigo"] or "")):
        detalhe.append(
            {
                "fornecedor": dados.nome_fornecedor(row, fornecedores),
                "codigo": row["codigo"] or "-",
                "tipo_nf": _tipo_nf(row),
                "categoria": row["categoria"] or "-",
                "parcela": _parcela_label(row),
                "vencimento": row["data_vencimento"],
                "dias": row["dias_para_vencer"],
                "valor": row["valor_parcela"],
                "saldo": row["saldo"],
            }
        )
    payload["secoes"].append(
        _secao(
            "DETALHE — CONTAS A VENCER",
            [
                _col("fornecedor", "Fornecedor", 27),
                _col("codigo", "Código", 13),
                _col("tipo_nf", "Tipo/NF", 16),
                _col("categoria", "Categoria", 12),
                _col("parcela", "Parcela", 8),
                _col("vencimento", "Vencimento", 11, "data"),
                _col("dias", "Dias", 7, "inteiro"),
                _col("valor", "Valor", 12, "moeda"),
                _col("saldo", "Saldo", 12, "moeda"),
            ],
            detalhe,
            {"valor": sum(r["valor_parcela"] for r in rows), "saldo": float(total)},
        )
    )
    payload["notas"] = [
        "Considera somente parcelas em aberto com vencimento dentro do período selecionado.",
        "Parcelas vencidas antes da data inicial não entram neste relatório; use Contas Vencidas.",
    ]
    return payload


def _relatorio_contas_vencidas(db, params, fornecedores, usuario_email) -> dict:
    hoje = dados.hoje_brasil()
    agrupar = params.get("agrupar_por") or "fornecedor"
    if agrupar not in ("fornecedor", "faixa"):
        raise ParametroRelatorioError("Agrupamento inválido. Use 'fornecedor' ou 'faixa'.", 422)
    titulos = _titulos_filtrados(db, params, hoje)
    rows = [r for r in dados.parcelas_abertas(titulos, hoje) if r["dias_atraso"] > 0]
    total = dados.somar_moeda(rows, "saldo")
    maior_atraso = max((r["dias_atraso"] for r in rows), default=0)
    venc_mais_antigo = min((r["data_vencimento"] for r in rows if r["data_vencimento"]), default=None)
    payload = _payload_base(
        "contas_vencidas",
        "Contas Vencidas",
        f"Snapshot de hoje ({_fmt_data_br(hoje)})",
        params,
        fornecedores,
        usuario_email,
        extras=[("Agrupamento", "Fornecedor" if agrupar == "fornecedor" else "Faixa de atraso")],
    )
    payload["resumo"] = [
        _resumo("Total vencido", float(total)),
        _resumo("Parcelas vencidas", len(rows), "inteiro"),
        _resumo("Títulos", len({r["conta_id"] for r in rows}), "inteiro"),
        _resumo("Maior atraso (dias)", maior_atraso, "inteiro"),
        _resumo("Vencimento mais antigo", venc_mais_antigo or "-", "data"),
    ]

    faixas = ["1-30 dias", "31-60 dias", "61-90 dias", "Acima de 90 dias"]
    aging_rows = []
    for faixa in faixas:
        selecao = [r for r in rows if dados.aging_faixa(r["dias_atraso"]) == faixa]
        aging_rows.append(
            {
                "faixa": faixa,
                "parcelas": len(selecao),
                "titulos": len({r["conta_id"] for r in selecao}),
                "valor": float(dados.somar_moeda(selecao, "saldo")),
            }
        )
    payload["secoes"].append(
        _secao(
            "AGING",
            [
                _col("faixa", "Faixa de atraso", 24),
                _col("parcelas", "Parcelas", 13, "inteiro"),
                _col("titulos", "Títulos", 13, "inteiro"),
                _col("valor", "Valor vencido", 18, "moeda"),
            ],
            aging_rows,
            {"parcelas": len(rows), "valor": float(total)},
        )
    )

    if agrupar == "fornecedor":
        grupo_rows = []
        for nome, linhas in _agrupar_fornecedor(rows, fornecedores):
            grupo_rows.append(
                {
                    "fornecedor": nome,
                    "parcelas": len(linhas),
                    "valor": float(dados.somar_moeda(linhas, "saldo")),
                }
            )
        grupo_rows.sort(key=lambda g: (-g["valor"], normalizar_texto(g["fornecedor"])))
        payload["secoes"].append(
            _secao(
                "POR FORNECEDOR",
                [
                    _col("fornecedor", "Fornecedor", 38),
                    _col("parcelas", "Parcelas", 14, "inteiro"),
                    _col("valor", "Valor vencido", 20, "moeda"),
                ],
                grupo_rows,
                {"parcelas": len(rows), "valor": float(total)},
            )
        )
    else:
        payload["secoes"].append(
            _secao(
                "POR FAIXA DE ATRASO",
                [
                    _col("faixa", "Faixa de atraso", 24),
                    _col("parcelas", "Parcelas", 13, "inteiro"),
                    _col("titulos", "Títulos", 13, "inteiro"),
                    _col("valor", "Valor vencido", 18, "moeda"),
                ],
                aging_rows,
                {"parcelas": len(rows), "valor": float(total)},
            )
        )

    detalhe = []
    for row in sorted(rows, key=lambda r: (-r["dias_atraso"], r["codigo"] or "")):
        detalhe.append(
            {
                "fornecedor": dados.nome_fornecedor(row, fornecedores),
                "codigo": row["codigo"] or "-",
                "tipo_nf": _tipo_nf(row),
                "categoria": row["categoria"] or "-",
                "parcela": _parcela_label(row),
                "vencimento": row["data_vencimento"],
                "dias_atraso": row["dias_atraso"],
                "valor": row["valor_parcela"],
                "saldo": row["saldo"],
            }
        )
    payload["secoes"].append(
        _secao(
            "DETALHE — CONTAS VENCIDAS",
            [
                _col("fornecedor", "Fornecedor", 27),
                _col("codigo", "Código", 13),
                _col("tipo_nf", "Tipo/NF", 16),
                _col("categoria", "Categoria", 12),
                _col("parcela", "Parcela", 8),
                _col("vencimento", "Vencimento", 11, "data"),
                _col("dias_atraso", "Atraso (dias)", 11, "inteiro"),
                _col("valor", "Valor", 12, "moeda"),
                _col("saldo", "Saldo", 12, "moeda"),
            ],
            detalhe,
            {"valor": sum(r["valor_parcela"] for r in rows), "saldo": float(total)},
        )
    )
    payload["notas"] = [
        f"Considera parcelas em aberto com vencimento anterior a {_fmt_data_br(hoje)}.",
        "Inclui parcelas vencidas de títulos com pagamento parcial.",
    ]
    return payload


def _relatorio_previsao_saidas(db, params, fornecedores, usuario_email) -> dict:
    hoje = dados.hoje_brasil()
    de = _parse_data_param(params.get("vencimento_de"), "Vencimento inicial")
    ate = _parse_data_param(params.get("vencimento_ate"), "Vencimento final")
    de = de or hoje
    ate = ate or de + timedelta(days=90)
    if de < hoje:
        raise ParametroRelatorioError("A data inicial de vencimento não pode ser anterior a hoje.", 400)
    _validar_intervalo(de, ate, "data inicial", "data final")
    agrupamento = params.get("agrupamento") or "semana"
    if agrupamento not in ("semana", "mes"):
        raise ParametroRelatorioError("Agrupamento inválido. Use 'semana' ou 'mes'.", 422)
    incluir_vencidas = bool(params.get("incluir_vencidas"))

    titulos = _titulos_filtrados(db, params, hoje)
    abertas = dados.parcelas_abertas(titulos, hoje)
    rows = [r for r in abertas if r["data_vencimento"] and de <= r["data_vencimento"] <= ate]
    vencidas = [r for r in abertas if r["dias_atraso"] > 0] if incluir_vencidas else []
    total = dados.somar_moeda(rows, "saldo")
    modo_agrupamento = "semana" if agrupamento == "semana" else "mês"
    payload = _payload_base(
        "previsao_saidas",
        "Previsão de Saídas",
        f"Vencimentos de {_fmt_data_br(de)} a {_fmt_data_br(ate)} (por {modo_agrupamento})",
        params,
        fornecedores,
        usuario_email,
        extras=[
            ("Vencimento de", _fmt_data_br(de)),
            ("Vencimento até", _fmt_data_br(ate)),
            ("Agrupamento", "Semana" if agrupamento == "semana" else "Mês"),
            ("Incluir vencidas", "Sim" if incluir_vencidas else "Não"),
        ],
    )
    payload["resumo"] = [
        _resumo("Total previsto", float(total)),
        _resumo("Parcelas previstas", len(rows), "inteiro"),
        _resumo("Títulos", len({r["conta_id"] for r in rows}), "inteiro"),
    ]
    if incluir_vencidas:
        payload["resumo"].append(_resumo("Vencidas (bloco separado)", float(dados.somar_moeda(vencidas, "saldo"))))
        payload["resumo"].append(_resumo("Parcelas vencidas", len(vencidas), "inteiro"))

    if agrupamento == "semana":
        periodos: dict[int, list[dict]] = defaultdict(list)
        for row in rows:
            indice = (row["data_vencimento"] - de).days // 7
            periodos[indice].append(row)
        grupo_rows = []
        for indice, linhas in sorted(periodos.items()):
            inicio_bin = de + timedelta(days=7 * indice)
            fim_bin = min(inicio_bin + timedelta(days=6), ate)
            grupo_rows.append(
                {
                    "periodo": f"{_fmt_data_br(inicio_bin)} a {_fmt_data_br(fim_bin)}",
                    "parcelas": len(linhas),
                    "valor": float(dados.somar_moeda(linhas, "saldo")),
                }
            )
        titulo_grupo = "PREVISÃO POR SEMANA"
    else:
        periodos_mes: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            periodos_mes[row["data_vencimento"].strftime("%Y-%m")].append(row)
        grupo_rows = []
        for chave in sorted(periodos_mes):
            linhas = periodos_mes[chave]
            ano, mes = chave.split("-")
            grupo_rows.append(
                {
                    "periodo": f"{MESES.get(int(mes), mes)}/{ano}",
                    "parcelas": len(linhas),
                    "valor": float(dados.somar_moeda(linhas, "saldo")),
                }
            )
        titulo_grupo = "PREVISÃO POR MÊS"

    payload["secoes"].append(
        _secao(
            titulo_grupo,
            [
                _col("periodo", "Período", 26),
                _col("parcelas", "Parcelas", 14, "inteiro"),
                _col("valor", "Valor previsto", 20, "moeda"),
            ],
            grupo_rows,
            {"parcelas": len(rows), "valor": float(total)},
        )
    )

    fornecedor_rows = []
    for nome, linhas in _agrupar_fornecedor(rows, fornecedores):
        fornecedor_rows.append(
            {
                "fornecedor": nome,
                "parcelas": len(linhas),
                "valor": float(dados.somar_moeda(linhas, "saldo")),
            }
        )
    fornecedor_rows.sort(key=lambda g: (-g["valor"], normalizar_texto(g["fornecedor"])))
    payload["secoes"].append(
        _secao(
            "POR FORNECEDOR",
            [
                _col("fornecedor", "Fornecedor", 38),
                _col("parcelas", "Parcelas", 14, "inteiro"),
                _col("valor", "Valor previsto", 20, "moeda"),
            ],
            fornecedor_rows,
            {"parcelas": len(rows), "valor": float(total)},
        )
    )

    if incluir_vencidas:
        venc_rows = []
        for row in sorted(vencidas, key=lambda r: (r["data_vencimento"] or date.max, r["codigo"] or "")):
            venc_rows.append(
                {
                    "fornecedor": dados.nome_fornecedor(row, fornecedores),
                    "codigo": row["codigo"] or "-",
                    "parcela": _parcela_label(row),
                    "vencimento": row["data_vencimento"],
                    "dias_atraso": row["dias_atraso"],
                    "saldo": row["saldo"],
                }
            )
        payload["secoes"].append(
            _secao(
                "VENCIDAS — BLOCO SEPARADO",
                [
                    _col("fornecedor", "Fornecedor", 34),
                    _col("codigo", "Código", 14),
                    _col("parcela", "Parcela", 9),
                    _col("vencimento", "Vencimento", 12, "data"),
                    _col("dias_atraso", "Atraso (dias)", 11, "inteiro"),
                    _col("saldo", "Saldo", 14, "moeda"),
                ],
                venc_rows,
                {"saldo": float(dados.somar_moeda(vencidas, "saldo"))},
            )
        )

    detalhe = []
    for row in sorted(rows, key=lambda r: (r["data_vencimento"], r["codigo"] or "")):
        detalhe.append(
            {
                "fornecedor": dados.nome_fornecedor(row, fornecedores),
                "codigo": row["codigo"] or "-",
                "tipo_nf": _tipo_nf(row),
                "categoria": row["categoria"] or "-",
                "parcela": _parcela_label(row),
                "vencimento": row["data_vencimento"],
                "dias": row["dias_para_vencer"],
                "valor": row["valor_parcela"],
                "saldo": row["saldo"],
            }
        )
    payload["secoes"].append(
        _secao(
            "DETALHE — SALDO FUTURO",
            [
                _col("fornecedor", "Fornecedor", 27),
                _col("codigo", "Código", 13),
                _col("tipo_nf", "Tipo/NF", 16),
                _col("categoria", "Categoria", 12),
                _col("parcela", "Parcela", 8),
                _col("vencimento", "Vencimento", 11, "data"),
                _col("dias", "Dias", 7, "inteiro"),
                _col("valor", "Valor", 12, "moeda"),
                _col("saldo", "Saldo", 12, "moeda"),
            ],
            detalhe,
            {"valor": sum(r["valor_parcela"] for r in rows), "saldo": float(total)},
        )
    )
    payload["notas"] = [
        f"Previsão baseada no saldo atual em aberto com vencimento de {_fmt_data_br(de)} a {_fmt_data_br(ate)}.",
        "Não desconta pagamentos futuros; representa o saldo em aberto hoje.",
    ]
    if incluir_vencidas:
        payload["notas"].append("As parcelas vencidas aparecem em bloco separado e não somam o total previsto.")
    return payload


def _relatorio_contas_pagas(db, params, fornecedores, usuario_email) -> dict:
    hoje = dados.hoje_brasil()
    inicio_mes, fim_mes = _mes_corrente(hoje)
    de = _parse_data_param(params.get("pagamento_de"), "Pagamento inicial") or inicio_mes
    ate = _parse_data_param(params.get("pagamento_ate"), "Pagamento final") or fim_mes
    _validar_intervalo(de, ate, "data inicial", "data final")
    agrupar = params.get("agrupar_por") or "fornecedor"
    if agrupar not in ("fornecedor", "forma_pagamento", "dia"):
        raise ParametroRelatorioError("Agrupamento inválido. Use 'fornecedor', 'forma_pagamento' ou 'dia'.", 422)
    forma_filtro = (params.get("forma_pagamento") or "").strip().lower() or None

    titulos = _titulos_filtrados(db, params, hoje)
    rows = [
        r
        for r in dados.baixas_detalhadas(titulos)
        if r["data_pagamento"]
        and de <= r["data_pagamento"] <= ate
        and (not forma_filtro or (r.get("forma_pagamento") or "").strip().lower() == forma_filtro)
    ]
    rows.sort(key=lambda r: (r["data_pagamento"], r["codigo"] or "", r["baixa_id"] or 0))
    principal = dados.somar_moeda(rows, "valor_pago")
    juros = dados.somar_moeda(rows, "juros")
    multa = dados.somar_moeda(rows, "multa")
    descontos = dados.somar_moeda(rows, "desconto")
    desembolso = dados.somar_moeda(rows, "desembolso")
    payload = _payload_base(
        "contas_pagas",
        "Contas Pagas",
        f"Pagamentos de {_fmt_data_br(de)} a {_fmt_data_br(ate)} (por data de pagamento)",
        params,
        fornecedores,
        usuario_email,
        extras=[
            ("Pagamento de", _fmt_data_br(de)),
            ("Pagamento até", _fmt_data_br(ate)),
            (
                "Agrupamento",
                {"fornecedor": "Fornecedor", "forma_pagamento": "Forma de pagamento", "dia": "Dia"}[agrupar],
            ),
        ],
    )
    payload["resumo"] = [
        _resumo("Total desembolsado", float(desembolso)),
        _resumo("Principal pago", float(principal)),
        _resumo("Juros", float(juros)),
        _resumo("Multa", float(multa)),
        _resumo("Descontos", float(descontos)),
        _resumo("Quantidade de baixas", len(rows), "inteiro"),
    ]

    grupos: dict = defaultdict(list)
    for row in rows:
        if agrupar == "fornecedor":
            chave = dados.chave_fornecedor(row)
        elif agrupar == "forma_pagamento":
            chave = (row.get("forma_pagamento") or "").strip().lower()
        else:
            chave = row["data_pagamento"]
        grupos[chave].append(row)

    grupo_rows = []
    for chave, linhas in grupos.items():
        if agrupar == "fornecedor":
            rotulo = dados.nome_fornecedor(linhas[0], fornecedores)
        elif agrupar == "forma_pagamento":
            rotulo = _rotulo_forma(chave)
        else:
            rotulo = chave
        grupo_rows.append(
            {
                "grupo": rotulo,
                "baixas": len(linhas),
                "principal": float(dados.somar_moeda(linhas, "valor_pago")),
                "juros": float(dados.somar_moeda(linhas, "juros")),
                "multa": float(dados.somar_moeda(linhas, "multa")),
                "descontos": float(dados.somar_moeda(linhas, "desconto")),
                "desembolso": float(dados.somar_moeda(linhas, "desembolso")),
            }
        )
    if agrupar == "fornecedor":
        grupo_rows.sort(key=lambda g: normalizar_texto(g["grupo"]))
        rotulo_grupo = "POR FORNECEDOR"
        rotulo_coluna = "Fornecedor"
    elif agrupar == "forma_pagamento":
        grupo_rows.sort(key=lambda g: normalizar_texto(g["grupo"]))
        rotulo_grupo = "POR FORMA DE PAGAMENTO"
        rotulo_coluna = "Forma de pagamento"
    else:
        grupo_rows.sort(key=lambda g: g["grupo"])
        rotulo_grupo = "POR DIA"
        rotulo_coluna = "Data do pagamento"

    coluna_grupo = _col("grupo", rotulo_coluna, 26, "data" if agrupar == "dia" else "texto")
    payload["secoes"].append(
        _secao(
            rotulo_grupo,
            [
                coluna_grupo,
                _col("baixas", "Baixas", 9, "inteiro"),
                _col("principal", "Principal", 13, "moeda"),
                _col("juros", "Juros", 10, "moeda"),
                _col("multa", "Multa", 10, "moeda"),
                _col("descontos", "Descontos", 11, "moeda"),
                _col("desembolso", "Desembolso", 14, "moeda"),
            ],
            grupo_rows,
            {
                "baixas": len(rows),
                "principal": float(principal),
                "juros": float(juros),
                "multa": float(multa),
                "descontos": float(descontos),
                "desembolso": float(desembolso),
            },
        )
    )

    detalhe = []
    for row in rows:
        detalhe.append(
            {
                "data_pagamento": row["data_pagamento"],
                "fornecedor": dados.nome_fornecedor(row, fornecedores),
                "codigo": row["codigo"] or "-",
                "tipo_nf": _tipo_nf(row),
                "categoria": row["categoria"] or "-",
                "parcela": _parcela_label(row),
                "vencimento": row["data_vencimento"],
                "principal": row["valor_pago"],
                "juros": row["juros"],
                "multa": row["multa"],
                "desconto": row["desconto"],
                "desembolso": row["desembolso"],
                "forma": _rotulo_forma(row.get("forma_pagamento")),
                "comprovante": f"#{row['comprovante_id']}" if row.get("comprovante_id") else "-",
            }
        )
    payload["secoes"].append(
        _secao(
            "DETALHE — PAGAMENTOS REALIZADOS",
            [
                _col("data_pagamento", "Pagamento", 11, "data"),
                _col("fornecedor", "Fornecedor", 24),
                _col("codigo", "Código", 12),
                _col("tipo_nf", "Tipo/NF", 15),
                _col("categoria", "Categoria", 11),
                _col("parcela", "Parcela", 7),
                _col("vencimento", "Vencimento", 10, "data"),
                _col("principal", "Principal", 11, "moeda"),
                _col("juros", "Juros", 9, "moeda"),
                _col("multa", "Multa", 9, "moeda"),
                _col("desconto", "Desconto", 10, "moeda"),
                _col("desembolso", "Desembolso", 12, "moeda"),
                _col("forma", "Forma", 9),
                _col("comprovante", "Comprov.", 8),
            ],
            detalhe,
            {
                "principal": float(principal),
                "juros": float(juros),
                "multa": float(multa),
                "desconto": float(descontos),
                "desembolso": float(desembolso),
            },
        )
    )
    payload["notas"] = [
        "Regime de caixa: considera a data de pagamento das baixas no período selecionado.",
        "Inclui baixas parciais (uma linha por baixa). Juros e multa não abatem saldo; desconto abate.",
        "Total desembolsado = principal pago + juros + multa. Estornos não aparecem neste relatório.",
    ]
    return payload


def _relatorio_por_fornecedor(db, params, fornecedores, usuario_email) -> dict:
    hoje = dados.hoje_brasil()
    inicio_mes, fim_mes = _mes_corrente(hoje)
    de = _parse_data_param(params.get("pagamento_de"), "Pagamento inicial") or inicio_mes
    ate = _parse_data_param(params.get("pagamento_ate"), "Pagamento final") or fim_mes
    _validar_intervalo(de, ate, "data inicial", "data final")
    forma_filtro = (params.get("forma_pagamento") or "").strip().lower() or None
    fornecedor_filtro_id = params.get("fornecedor_id")

    titulos = _titulos_filtrados(db, params, hoje)
    abertas = dados.parcelas_abertas(titulos, hoje)
    baixas = [
        r
        for r in dados.baixas_detalhadas(titulos)
        if r["data_pagamento"]
        and de <= r["data_pagamento"] <= ate
        and (not forma_filtro or (r.get("forma_pagamento") or "").strip().lower() == forma_filtro)
    ]

    grupos: dict[tuple, dict] = {}

    def _grupo(item: dict) -> dict:
        chave = dados.chave_fornecedor(item)
        if chave not in grupos:
            grupos[chave] = {
                "nome": dados.nome_fornecedor(item, fornecedores),
                "aberto": Decimal("0"),
                "vencido": Decimal("0"),
                "a_vencer": Decimal("0"),
                "principal": Decimal("0"),
                "juros": Decimal("0"),
                "multa": Decimal("0"),
                "descontos": Decimal("0"),
                "desembolso": Decimal("0"),
                "parcelas_abertas": 0,
                "baixas": 0,
            }
        return grupos[chave]

    for row in abertas:
        grupo = _grupo(row)
        valor = dados.decimal_valor(row["saldo"])
        grupo["aberto"] += valor
        grupo["parcelas_abertas"] += 1
        if row["dias_atraso"] > 0:
            grupo["vencido"] += valor
        else:
            grupo["a_vencer"] += valor
    for row in baixas:
        grupo = _grupo(row)
        grupo["principal"] += dados.decimal_valor(row["valor_pago"])
        grupo["juros"] += dados.decimal_valor(row["juros"])
        grupo["multa"] += dados.decimal_valor(row["multa"])
        grupo["descontos"] += dados.decimal_valor(row["desconto"])
        grupo["desembolso"] += dados.decimal_valor(row["desembolso"])
        grupo["baixas"] += 1

    ativos_grupos = [g for g in grupos.values() if g["aberto"] > 0 or g["baixas"] > 0]
    ativos_grupos.sort(key=lambda g: normalizar_texto(g["nome"]))

    total_aberto = sum((dados.arredondar(g["aberto"]) for g in ativos_grupos), Decimal("0"))
    total_vencido = sum((dados.arredondar(g["vencido"]) for g in ativos_grupos), Decimal("0"))
    total_a_vencer = sum((dados.arredondar(g["a_vencer"]) for g in ativos_grupos), Decimal("0"))
    total_principal = sum((dados.arredondar(g["principal"]) for g in ativos_grupos), Decimal("0"))
    total_juros = sum((dados.arredondar(g["juros"]) for g in ativos_grupos), Decimal("0"))
    total_multa = sum((dados.arredondar(g["multa"]) for g in ativos_grupos), Decimal("0"))
    total_descontos = sum((dados.arredondar(g["descontos"]) for g in ativos_grupos), Decimal("0"))
    total_desembolso = sum((dados.arredondar(g["desembolso"]) for g in ativos_grupos), Decimal("0"))

    payload = _payload_base(
        "por_fornecedor",
        "Posição e Pagamentos por Fornecedor",
        f"Saldo em aberto em {_fmt_data_br(hoje)}; pagamentos de {_fmt_data_br(de)} a {_fmt_data_br(ate)}",
        params,
        fornecedores,
        usuario_email,
        extras=[
            ("Saldo em aberto em", _fmt_data_br(hoje)),
            ("Pagamento de", _fmt_data_br(de)),
            ("Pagamento até", _fmt_data_br(ate)),
        ],
    )
    payload["resumo"] = [
        _resumo("Fornecedores com movimento", len(ativos_grupos), "inteiro"),
        _resumo("Total em aberto", float(total_aberto)),
        _resumo("Vencido", float(total_vencido)),
        _resumo("A vencer", float(total_a_vencer)),
        _resumo("Principal pago no período", float(total_principal)),
        _resumo("Juros", float(total_juros)),
        _resumo("Multa", float(total_multa)),
        _resumo("Descontos", float(total_descontos)),
        _resumo("Total desembolsado", float(total_desembolso)),
    ]

    grupo_rows = []
    for g in ativos_grupos:
        grupo_rows.append(
            {
                "fornecedor": g["nome"],
                "parcelas_abertas": g["parcelas_abertas"],
                "aberto": float(dados.arredondar(g["aberto"])),
                "vencido": float(dados.arredondar(g["vencido"])),
                "a_vencer": float(dados.arredondar(g["a_vencer"])),
                "principal": float(dados.arredondar(g["principal"])),
                "juros": float(dados.arredondar(g["juros"])),
                "multa": float(dados.arredondar(g["multa"])),
                "descontos": float(dados.arredondar(g["descontos"])),
                "desembolso": float(dados.arredondar(g["desembolso"])),
            }
        )
    payload["secoes"].append(
        _secao(
            "POR FORNECEDOR",
            [
                _col("fornecedor", "Fornecedor", 28),
                _col("parcelas_abertas", "Parcelas", 8, "inteiro"),
                _col("aberto", "Saldo aberto", 13, "moeda"),
                _col("vencido", "Vencido", 12, "moeda"),
                _col("a_vencer", "A vencer", 12, "moeda"),
                _col("principal", "Principal pago", 13, "moeda"),
                _col("juros", "Juros", 10, "moeda"),
                _col("multa", "Multa", 10, "moeda"),
                _col("descontos", "Descontos", 11, "moeda"),
                _col("desembolso", "Desembolso", 13, "moeda"),
            ],
            grupo_rows,
            {
                "parcelas_abertas": sum(g["parcelas_abertas"] for g in ativos_grupos),
                "aberto": float(total_aberto),
                "vencido": float(total_vencido),
                "a_vencer": float(total_a_vencer),
                "principal": float(total_principal),
                "juros": float(total_juros),
                "multa": float(total_multa),
                "descontos": float(total_descontos),
                "desembolso": float(total_desembolso),
            },
        )
    )

    if fornecedor_filtro_id is not None:
        fornecedor = fornecedores.get(fornecedor_filtro_id)
        nome = (fornecedor or {}).get("nome") or f"Fornecedor #{fornecedor_filtro_id}"
        abertas_fornecedor = [
            r
            for r in abertas
            if r.get("fornecedor_id") == fornecedor_filtro_id
            or (r.get("fornecedor_id") is None and dados.chave_fornecedor(r) == ("id", fornecedor_filtro_id))
        ]
        baixas_fornecedor = [
            r
            for r in baixas
            if r.get("fornecedor_id") == fornecedor_filtro_id
            or (r.get("fornecedor_id") is None and dados.chave_fornecedor(r) == ("id", fornecedor_filtro_id))
        ]
        detalhe_aberto = []
        for row in sorted(abertas_fornecedor, key=lambda r: (r["data_vencimento"] or date.max, r["codigo"] or "")):
            detalhe_aberto.append(
                {
                    "codigo": row["codigo"] or "-",
                    "tipo_nf": _tipo_nf(row),
                    "categoria": row["categoria"] or "-",
                    "parcela": _parcela_label(row),
                    "vencimento": row["data_vencimento"],
                    "situacao": _situacao_aberta(row),
                    "valor": row["valor_parcela"],
                    "saldo": row["saldo"],
                }
            )
        payload["secoes"].append(
            _secao(
                f"EM ABERTO — {nome.upper()}",
                [
                    _col("codigo", "Código", 14),
                    _col("tipo_nf", "Tipo/NF", 20),
                    _col("categoria", "Categoria", 16),
                    _col("parcela", "Parcela", 9),
                    _col("vencimento", "Vencimento", 12, "data"),
                    _col("situacao", "Situação", 16),
                    _col("valor", "Valor", 13, "moeda"),
                    _col("saldo", "Saldo", 13, "moeda"),
                ],
                detalhe_aberto,
                {
                    "valor": sum(r["valor_parcela"] for r in abertas_fornecedor),
                    "saldo": float(dados.somar_moeda(abertas_fornecedor, "saldo")),
                },
            )
        )
        detalhe_pagos = []
        for row in sorted(
            baixas_fornecedor, key=lambda r: (r["data_pagamento"], r["codigo"] or "", r["baixa_id"] or 0)
        ):
            detalhe_pagos.append(
                {
                    "data_pagamento": row["data_pagamento"],
                    "codigo": row["codigo"] or "-",
                    "tipo_nf": _tipo_nf(row),
                    "parcela": _parcela_label(row),
                    "vencimento": row["data_vencimento"],
                    "principal": row["valor_pago"],
                    "juros": row["juros"],
                    "multa": row["multa"],
                    "desconto": row["desconto"],
                    "desembolso": row["desembolso"],
                    "forma": _rotulo_forma(row.get("forma_pagamento")),
                }
            )
        payload["secoes"].append(
            _secao(
                f"PAGAMENTOS NO PERÍODO — {nome.upper()}",
                [
                    _col("data_pagamento", "Pagamento", 11, "data"),
                    _col("codigo", "Código", 12),
                    _col("tipo_nf", "Tipo/NF", 17),
                    _col("parcela", "Parcela", 8),
                    _col("vencimento", "Vencimento", 11, "data"),
                    _col("principal", "Principal", 11, "moeda"),
                    _col("juros", "Juros", 9, "moeda"),
                    _col("multa", "Multa", 9, "moeda"),
                    _col("desconto", "Desconto", 10, "moeda"),
                    _col("desembolso", "Desembolso", 12, "moeda"),
                    _col("forma", "Forma", 9),
                ],
                detalhe_pagos,
                {
                    "principal": float(dados.somar_moeda(baixas_fornecedor, "valor_pago")),
                    "juros": float(dados.somar_moeda(baixas_fornecedor, "juros")),
                    "multa": float(dados.somar_moeda(baixas_fornecedor, "multa")),
                    "desconto": float(dados.somar_moeda(baixas_fornecedor, "desconto")),
                    "desembolso": float(dados.somar_moeda(baixas_fornecedor, "desembolso")),
                },
            )
        )

    payload["notas"] = [
        f"Saldo em aberto calculado com os dados cadastrados em {_fmt_data_br(hoje)}.",
        f"Pagamentos consideram a data de pagamento de {_fmt_data_br(de)} a {_fmt_data_br(ate)}.",
        "A parte de saldo é snapshot de hoje; não há reconstrução de saldo histórico retroativo.",
    ]
    return payload


def _relatorio_resumo_periodo(db, params, fornecedores, usuario_email) -> dict:
    hoje = dados.hoje_brasil()
    inicio_mes, fim_mes = _mes_corrente(hoje)
    de = _parse_data_param(params.get("data_de"), "Data inicial") or inicio_mes
    ate = _parse_data_param(params.get("data_ate"), "Data final") or fim_mes
    _validar_intervalo(de, ate, "data inicial", "data final")

    titulos = dados.carregar_titulos(
        db,
        ativo=None,
        fornecedor_id=params.get("fornecedor_id"),
        categoria=params.get("categoria"),
        tipo_documento=params.get("tipo_documento"),
        hoje=hoje,
    )
    ativos = [t for t in titulos if t.get("ativo", True) is not False]
    cancelados = [t for t in titulos if t.get("ativo", True) is False]

    vencimentos = []
    for titulo in ativos:
        for parcela in titulo.get("parcelas") or []:
            venc = dados.parse_data(parcela.get("data_vencimento"))
            if venc and de <= venc <= ate:
                vencimentos.append(
                    {
                        "titulo": titulo,
                        "parcela": parcela,
                        "vencimento": venc,
                        "valor_parcela": float(dados.arredondar(parcela.get("valor"))),
                        "saldo": float(dados.arredondar(parcela.get("saldo"))),
                        "status": parcela.get("situacao") or "-",
                    }
                )
    vencimentos.sort(key=lambda r: (r["vencimento"], r["titulo"].get("codigo") or "", r["parcela"].get("numero") or 0))

    pagamentos = [
        r for r in dados.baixas_detalhadas(ativos) if r["data_pagamento"] and de <= r["data_pagamento"] <= ate
    ]
    pagamentos.sort(key=lambda r: (r["data_pagamento"], r["codigo"] or "", r["baixa_id"] or 0))

    lancamentos = []
    for titulo in ativos:
        criado = dados.data_local(titulo.get("created_at"))
        if criado and de <= criado <= ate:
            lancamentos.append({"titulo": titulo, "data_lancamento": criado})
    lancamentos.sort(key=lambda r: (r["data_lancamento"], r["titulo"].get("codigo") or ""))
    for item in lancamentos:
        item["data_lancamento"] = dados.data_local(item["titulo"].get("created_at"))
        item["data_lancamento"] = dados.data_local(item["titulo"].get("created_at")) or item["data_lancamento"]

    cancelamentos = []
    for titulo in cancelados:
        cancelado_em = titulo.get("cancelado_em")
        cancelado_dia = dados.data_local(cancelado_em)
        if cancelado_dia and de <= cancelado_dia <= ate:
            cancelamentos.append({"titulo": titulo, "data_cancelamento": cancelado_dia})
    cancelamentos.sort(key=lambda r: (r["data_cancelamento"], r["titulo"].get("codigo") or ""))

    abertas = dados.parcelas_abertas(ativos, hoje)

    total_venc_valor = sum((Decimal(str(v["valor_parcela"])) for v in vencimentos), Decimal("0"))
    total_venc_saldo = sum((Decimal(str(v["saldo"])) for v in vencimentos), Decimal("0"))
    total_pg_principal = dados.somar_moeda(pagamentos, "valor_pago")
    total_pg_juros = dados.somar_moeda(pagamentos, "juros")
    total_pg_multa = dados.somar_moeda(pagamentos, "multa")
    total_pg_desconto = dados.somar_moeda(pagamentos, "desconto")
    total_pg_desembolso = dados.somar_moeda(pagamentos, "desembolso")
    total_lanc_valor = sum((Decimal(str(t["titulo"].get("valor_total") or 0)) for t in lancamentos), Decimal("0"))
    total_canc_valor = sum((Decimal(str(t["titulo"].get("valor_total") or 0)) for t in cancelamentos), Decimal("0"))
    total_aberto = dados.somar_moeda(abertas, "saldo")
    total_vencido = dados.somar_moeda([r for r in abertas if r["dias_atraso"] > 0], "saldo")

    payload = _payload_base(
        "resumo_periodo",
        "Resumo do Período",
        f"Período de {_fmt_data_br(de)} a {_fmt_data_br(ate)} (bases de data indicadas em cada seção)",
        params,
        fornecedores,
        usuario_email,
        extras=[("Período de", _fmt_data_br(de)), ("Período até", _fmt_data_br(ate))],
    )
    payload["resumo"] = [
        _resumo("Vencimentos no período", float(dados.arredondar(total_venc_valor))),
        _resumo("Saldo atual dos vencimentos", float(dados.arredondar(total_venc_saldo))),
        _resumo("Pagamentos no período", float(total_pg_desembolso)),
        _resumo("Principal pago no período", float(total_pg_principal)),
        _resumo("Títulos lançados", len(lancamentos), "inteiro"),
        _resumo("Valor lançado", float(dados.arredondar(total_lanc_valor))),
        _resumo("Cancelamentos", len(cancelamentos), "inteiro"),
        _resumo("Posição atual em aberto", float(total_aberto)),
        _resumo("Vencido hoje", float(total_vencido)),
    ]

    def _linhas_vencimentos():
        linhas = []
        for item in vencimentos:
            titulo = item["titulo"]
            parcela = item["parcela"]
            linhas.append(
                {
                    "fornecedor": dados.nome_fornecedor(titulo, fornecedores),
                    "codigo": titulo.get("codigo") or "-",
                    "tipo_nf": _tipo_nf(titulo),
                    "parcela": f"{parcela.get('numero')}/{titulo.get('quantidade_parcelas')}",
                    "vencimento": item["vencimento"],
                    "valor_parcela": item["valor_parcela"],
                    "saldo": item["saldo"],
                    "status": item["status"],
                }
            )
        return linhas

    payload["secoes"].append(
        _secao(
            "VENCIMENTOS NO PERÍODO (POR VENCIMENTO)",
            [
                _col("fornecedor", "Fornecedor", 27),
                _col("codigo", "Código", 13),
                _col("tipo_nf", "Tipo/NF", 17),
                _col("parcela", "Parcela", 8),
                _col("vencimento", "Vencimento", 11, "data"),
                _col("valor_parcela", "Valor da parcela", 13, "moeda"),
                _col("saldo", "Saldo atual", 13, "moeda"),
                _col("status", "Situação", 12),
            ],
            _linhas_vencimentos(),
            {
                "valor_parcela": float(dados.arredondar(total_venc_valor)),
                "saldo": float(dados.arredondar(total_venc_saldo)),
            },
        )
    )

    linhas_pagamentos = []
    for row in pagamentos:
        linhas_pagamentos.append(
            {
                "data_pagamento": row["data_pagamento"],
                "fornecedor": dados.nome_fornecedor(row, fornecedores),
                "codigo": row["codigo"] or "-",
                "tipo_nf": _tipo_nf(row),
                "parcela": _parcela_label(row),
                "principal": row["valor_pago"],
                "juros": row["juros"],
                "multa": row["multa"],
                "desconto": row["desconto"],
                "desembolso": row["desembolso"],
                "forma": _rotulo_forma(row.get("forma_pagamento")),
            }
        )
    payload["secoes"].append(
        _secao(
            "PAGAMENTOS NO PERÍODO (POR DATA DE PAGAMENTO)",
            [
                _col("data_pagamento", "Pagamento", 11, "data"),
                _col("fornecedor", "Fornecedor", 26),
                _col("codigo", "Código", 12),
                _col("tipo_nf", "Tipo/NF", 16),
                _col("parcela", "Parcela", 8),
                _col("principal", "Principal", 11, "moeda"),
                _col("juros", "Juros", 9, "moeda"),
                _col("multa", "Multa", 9, "moeda"),
                _col("desconto", "Desconto", 10, "moeda"),
                _col("desembolso", "Desembolso", 12, "moeda"),
                _col("forma", "Forma", 9),
            ],
            linhas_pagamentos,
            {
                "principal": float(total_pg_principal),
                "juros": float(total_pg_juros),
                "multa": float(total_pg_multa),
                "desconto": float(total_pg_desconto),
                "desembolso": float(total_pg_desembolso),
            },
        )
    )

    linhas_lanc = []
    for item in lancamentos:
        titulo = item["titulo"]
        linhas_lanc.append(
            {
                "data_lancamento": item["data_lancamento"],
                "codigo": titulo.get("codigo") or "-",
                "fornecedor": dados.nome_fornecedor(titulo, fornecedores),
                "tipo_nf": _tipo_nf(titulo),
                "data_emissao": dados.parse_data(titulo.get("data_emissao")),
                "categoria": titulo.get("categoria") or "-",
                "valor_total": titulo.get("valor_total") or 0,
                "desconto": titulo.get("desconto") or 0,
                "saldo": titulo.get("saldo") or 0,
                "status": titulo.get("status") or "-",
            }
        )
    payload["secoes"].append(
        _secao(
            "TÍTULOS LANÇADOS NO PERÍODO (POR DATA DE LANÇAMENTO)",
            [
                _col("data_lancamento", "Lançamento", 11, "data"),
                _col("codigo", "Código", 12),
                _col("fornecedor", "Fornecedor", 25),
                _col("tipo_nf", "Tipo/NF", 16),
                _col("data_emissao", "Emissão", 10, "data"),
                _col("categoria", "Categoria", 12),
                _col("valor_total", "Valor total", 12, "moeda"),
                _col("desconto", "Desconto", 10, "moeda"),
                _col("saldo", "Saldo atual", 12, "moeda"),
                _col("status", "Status", 10),
            ],
            linhas_lanc,
            {
                "valor_total": float(dados.arredondar(total_lanc_valor)),
                "saldo": float(
                    dados.arredondar(
                        sum(
                            (Decimal(str(t.get("saldo") or 0)) for t in [i["titulo"] for i in lancamentos]),
                            Decimal("0"),
                        )
                    )
                ),
            },
        )
    )

    linhas_canc = []
    for item in cancelamentos:
        titulo = item["titulo"]
        linhas_canc.append(
            {
                "data_cancelamento": item["data_cancelamento"],
                "codigo": titulo.get("codigo") or "-",
                "fornecedor": dados.nome_fornecedor(titulo, fornecedores),
                "tipo_nf": _tipo_nf(titulo),
                "valor_total": titulo.get("valor_total") or 0,
                "motivo": titulo.get("motivo_cancelamento") or "-",
                "cancelado_por": titulo.get("cancelado_por") or "-",
            }
        )
    payload["secoes"].append(
        _secao(
            "CANCELAMENTOS NO PERÍODO (POR DATA DE CANCELAMENTO)",
            [
                _col("data_cancelamento", "Cancelamento", 12, "data"),
                _col("codigo", "Código", 14),
                _col("fornecedor", "Fornecedor", 28),
                _col("tipo_nf", "Tipo/NF", 18),
                _col("valor_total", "Valor total", 13, "moeda"),
                _col("motivo", "Motivo", 34),
                _col("cancelado_por", "Cancelado por", 22),
            ],
            linhas_canc,
            {"valor_total": float(dados.arredondar(total_canc_valor))},
        )
    )

    posicao_rows = []
    for nome, linhas in _agrupar_fornecedor(abertas, fornecedores):
        posicao_rows.append(
            {
                "fornecedor": nome,
                "parcelas": len(linhas),
                "saldo": float(dados.somar_moeda(linhas, "saldo")),
                "vencido": float(dados.somar_moeda([r for r in linhas if r["dias_atraso"] > 0], "saldo")),
            }
        )
    posicao_rows.sort(key=lambda g: (-g["saldo"], normalizar_texto(g["fornecedor"])))
    payload["secoes"].append(
        _secao(
            "POSIÇÃO ATUAL EM ABERTO (SNAPSHOT DE HOJE)",
            [
                _col("fornecedor", "Fornecedor", 34),
                _col("parcelas", "Parcelas", 14, "inteiro"),
                _col("saldo", "Saldo em aberto", 18, "moeda"),
                _col("vencido", "Vencido", 18, "moeda"),
            ],
            posicao_rows,
            {
                "parcelas": len(abertas),
                "saldo": float(total_aberto),
                "vencido": float(total_vencido),
            },
        )
    )

    payload["notas"] = [
        f"Vencimentos: parcelas de títulos ativos com vencimento de {_fmt_data_br(de)} a {_fmt_data_br(ate)}.",
        f"Pagamentos: baixas com data de pagamento de {_fmt_data_br(de)} a {_fmt_data_br(ate)}.",
        "Lançamentos e cancelamentos: data de cadastro/cancelamento no fuso de Brasília, "
        f"de {_fmt_data_br(de)} a {_fmt_data_br(ate)}.",
        f"Posição atual em aberto: snapshot de {_fmt_data_br(hoje)}.",
        "Resumo gerencial: os valores refletem o cadastro atual e as baixas existentes; "
        "não constitui balanço contábil retroativo, pois edições e cancelamentos não são versionados.",
    ]
    return payload


def _relatorio_recorrencias(db, params, fornecedores, usuario_email) -> dict:
    hoje = dados.hoje_brasil()
    mes = _parse_mes_param(params.get("mes"))
    ano, mes_num = int(mes[:4]), int(mes[5:])
    inicio = date(ano, mes_num, 1)
    ultimo_dia = calendar.monthrange(ano, mes_num)[1]
    fim = date(ano, mes_num, ultimo_dia)

    templates = ler_paginado(db.table("contas_pagar_recorrencias").select("*").eq("ativo", True))
    categorias_norm = dados.normalizar_categorias(params.get("categoria"))
    tipo_norm = normalizar_texto(params.get("tipo_documento")) if params.get("tipo_documento") else None
    filtrados = []
    for template in templates:
        if params.get("fornecedor_id") is not None and template.get("fornecedor_id") != params.get("fornecedor_id"):
            continue
        if categorias_norm and normalizar_texto(template.get("categoria")) not in categorias_norm:
            continue
        if tipo_norm and normalizar_texto(template.get("tipo_documento")) != tipo_norm:
            continue
        filtrados.append(template)
    filtrados.sort(key=lambda t: (normalizar_texto(t.get("descricao")), t.get("id") or 0))

    titulos_mes = dados.carregar_titulos(db, ativo=None, hoje=hoje)
    gerados_por_recorrencia: dict[int, dict] = {}
    for titulo in titulos_mes:
        if titulo.get("mes_referencia") != mes or titulo.get("recorrencia_id") is None:
            continue
        rec_id = titulo.get("recorrencia_id")
        atual = gerados_por_recorrencia.get(rec_id)
        if atual is None or (titulo.get("id") or 0) > (atual.get("id") or 0):
            gerados_por_recorrencia[rec_id] = titulo

    linhas = []
    total_mensal = Decimal("0")
    total_gerado = Decimal("0")
    pendentes = 0
    gerados = 0
    for template in filtrados:
        fid = template.get("fornecedor_id")
        fornecedor = fornecedores.get(fid) if fid is not None else None
        nome = (fornecedor or {}).get("nome") or "Sem fornecedor"
        valor = dados.arredondar(template.get("valor"))
        total_mensal += valor
        titulo = gerados_por_recorrencia.get(template.get("id"))
        if titulo:
            gerados += 1
            total_gerado += dados.arredondar(titulo.get("valor_total"))
            situacao = "Gerado"
            codigo = titulo.get("codigo") or "-"
            status = titulo.get("status") or "-"
            valor_gerado = float(dados.arredondar(titulo.get("valor_total")))
        else:
            pendentes += 1
            situacao = "Pendente"
            codigo = "-"
            status = "-"
            valor_gerado = 0.0
        linhas.append(
            {
                "fornecedor": nome,
                "descricao": template.get("descricao") or "-",
                "tipo_documento": template.get("tipo_documento") or "-",
                "categoria": template.get("categoria") or "-",
                "valor_mensal": float(valor),
                "dia_vencimento": template.get("dia_vencimento") or "-",
                "situacao": situacao,
                "codigo": codigo,
                "status_titulo": status,
                "valor_gerado": valor_gerado,
            }
        )

    payload = _payload_base(
        "recorrencias",
        "Despesas Recorrentes",
        f"Mês de referência: {MESES.get(mes_num, str(mes_num))}/{ano}",
        params,
        fornecedores,
        usuario_email,
        extras=[("Mês de referência", f"{mes_num:02d}/{ano}")],
    )
    payload["resumo"] = [
        _resumo("Templates ativos", len(filtrados), "inteiro"),
        _resumo("Valor mensal previsto", float(dados.arredondar(total_mensal))),
        _resumo("Títulos gerados", gerados, "inteiro"),
        _resumo("Valor gerado", float(dados.arredondar(total_gerado))),
        _resumo("Pendentes no mês", pendentes, "inteiro"),
        _resumo(
            "Valor pendente",
            float(
                dados.arredondar(
                    sum(
                        (
                            dados.arredondar(t.get("valor"))
                            for t in filtrados
                            if not gerados_por_recorrencia.get(t.get("id"))
                        ),
                        Decimal("0"),
                    )
                )
            ),
        ),
    ]
    payload["secoes"].append(
        _secao(
            f"RECORRÊNCIAS — {mes_num:02d}/{ano}",
            [
                _col("fornecedor", "Fornecedor", 25),
                _col("descricao", "Descrição", 30),
                _col("tipo_documento", "Tipo", 14),
                _col("categoria", "Categoria", 14),
                _col("valor_mensal", "Valor mensal", 12, "moeda"),
                _col("dia_vencimento", "Dia venc.", 8, "inteiro"),
                _col("situacao", "Situação", 11),
                _col("codigo", "Código gerado", 13),
                _col("status_titulo", "Status título", 12),
                _col("valor_gerado", "Valor gerado", 12, "moeda"),
            ],
            linhas,
            {
                "valor_mensal": float(dados.arredondar(total_mensal)),
                "valor_gerado": float(dados.arredondar(total_gerado)),
            },
        )
    )
    payload["notas"] = [
        "Lista os templates ativos; o mês cancelado de uma recorrência conta como já gerado.",
        "Período de referência: " + f"{_fmt_data_br(inicio)} a {_fmt_data_br(fim)}.",
    ]
    return payload


def _relatorio_auditoria(db, params, fornecedores, usuario_email) -> dict:
    hoje = dados.hoje_brasil()
    inicio_mes, fim_mes = _mes_corrente(hoje)
    de = _parse_data_param(params.get("data_de"), "Data inicial") or inicio_mes
    ate = _parse_data_param(params.get("data_ate"), "Data final") or fim_mes
    _validar_intervalo(de, ate, "data inicial", "data final")
    acao = (params.get("acao") or "").strip() or None
    if acao and acao not in ACOES_HISTORICO:
        raise ParametroRelatorioError(
            f"Ação inválida. Valores válidos: {', '.join(ACOES_HISTORICO)}.",
            422,
        )

    titulos = dados.carregar_titulos(
        db,
        ativo=None,
        fornecedor_id=params.get("fornecedor_id"),
        categoria=params.get("categoria"),
        tipo_documento=params.get("tipo_documento"),
        enriquecer=False,
    )
    categorias_norm = dados.normalizar_categorias(params.get("categoria"))
    titulos_por_id = {t.get("id"): t for t in titulos}
    historico = ler_paginado(db.table("contas_pagar_historico").select("*"))
    linhas_sel = []
    for item in historico:
        dia = dados.data_local(item.get("created_at"))
        if not dia or not (de <= dia <= ate):
            continue
        if acao and item.get("acao") != acao:
            continue
        titulo = titulos_por_id.get(item.get("conta_id"))
        if titulos_por_id and titulo is None:
            continue
        if titulo is None and (params.get("fornecedor_id") or categorias_norm or params.get("tipo_documento")):
            continue
        linhas_sel.append((item, titulo))
    linhas_sel.sort(key=lambda par: (str(par[0].get("created_at") or ""), par[0].get("id") or 0), reverse=True)

    linhas = []
    contagem_acao: dict[str, int] = defaultdict(int)
    for item, titulo in linhas_sel:
        titulo = titulo or {}
        rotulo = rotulo_acao(item.get("acao"))
        contagem_acao[rotulo] += 1
        linhas.append(
            {
                "datahora": item.get("created_at"),
                "usuario": item.get("usuario") or "-",
                "acao": rotulo,
                "codigo": titulo.get("codigo") or "-",
                "fornecedor": dados.nome_fornecedor(titulo, fornecedores) if titulo else "-",
                "detalhes": item.get("detalhes") or "-",
            }
        )

    payload = _payload_base(
        "auditoria",
        "Auditoria de Alterações",
        f"Ações de {_fmt_data_br(de)} a {_fmt_data_br(ate)} (por data/hora do histórico)",
        params,
        fornecedores,
        usuario_email,
        extras=[("Período de", _fmt_data_br(de)), ("Período até", _fmt_data_br(ate))],
    )
    if acao:
        payload["filtros"].append({"rotulo": "Ação", "valor": rotulo_acao(acao)})
    payload["resumo"] = [
        _resumo("Total de ações", len(linhas), "inteiro"),
        _resumo("Títulos distintos", len({r["codigo"] for r in linhas if r["codigo"] != "-"}), "inteiro"),
    ]
    acoes_rows = [
        {"acao": rotulo, "quantidade": quantidade}
        for rotulo, quantidade in sorted(contagem_acao.items(), key=lambda par: (-par[1], par[0]))
    ]
    payload["secoes"].append(
        _secao(
            "AÇÕES POR TIPO",
            [_col("acao", "Ação", 28), _col("quantidade", "Quantidade", 14, "inteiro")],
            acoes_rows,
            {"quantidade": len(linhas)},
        )
    )
    payload["secoes"].append(
        _secao(
            "HISTÓRICO DE AÇÕES",
            [
                _col("datahora", "Data/hora", 17, "datahora"),
                _col("usuario", "Usuário", 24),
                _col("acao", "Ação", 18),
                _col("codigo", "Código", 14),
                _col("fornecedor", "Fornecedor", 26),
                _col("detalhes", "Detalhes", 50),
            ],
            linhas,
        )
    )
    payload["notas"] = [
        "Considera os registros de histórico no período, com data/hora no fuso de Brasília.",
        "Inclui criação, edição, cancelamento, baixas, edições/estornos de baixa e geração por recorrência.",
    ]
    return payload


_BUILDERS = {
    "posicao_aberta": _relatorio_posicao_aberta,
    "contas_a_vencer": _relatorio_contas_a_vencer,
    "contas_vencidas": _relatorio_contas_vencidas,
    "previsao_saidas": _relatorio_previsao_saidas,
    "contas_pagas": _relatorio_contas_pagas,
    "por_fornecedor": _relatorio_por_fornecedor,
    "resumo_periodo": _relatorio_resumo_periodo,
    "recorrencias": _relatorio_recorrencias,
    "auditoria": _relatorio_auditoria,
}


def construir_relatorio(tipo: str, db, params: dict, usuario_email: str) -> dict:
    if tipo not in _BUILDERS:
        raise ParametroRelatorioError("Tipo de relatório inválido.", 422)
    params = dict(params or {})
    _validar_common(params)
    fornecedores = dados.mapa_fornecedores(db)
    return _BUILDERS[tipo](db, params, fornecedores, usuario_email)
