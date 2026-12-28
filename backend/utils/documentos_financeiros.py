import re
import unicodedata

TIPOS_DOCUMENTO = ["Nota Fiscal", "Boleto", "Pix", "Diversas", "Aluguel", "Imposto", "Folha Pag."]
FORMAS_PAGAMENTO = ["boleto", "dda", "pix", "ted", "dinheiro", "cartao"]
CATEGORIAS_CONTAS_PAGAR = [
    "COMBUSTIVEL",
    "MECANICA",
    "BORRACHARIA",
    "ALIMENTAÇÃO",
    "MATERIAL ESCRITORIO",
    "MATERIAL CONSTRUÇÃO",
    "EPI/EPC",
    "MATERIAL OBRAS",
    "IMPOSTO",
    "PROJETOS",
    "DETONAÇÕES",
    "OUTROS",
]
ACOES_HISTORICO = [
    "criacao",
    "edicao",
    "cancelamento",
    "baixa",
    "edicao_baixa",
    "estorno_baixa",
    "recorrencia",
]

ROTULOS_ACOES = {
    "criacao": "Criação",
    "edicao": "Edição",
    "cancelamento": "Cancelamento",
    "baixa": "Baixa",
    "edicao_baixa": "Edição de baixa",
    "estorno_baixa": "Estorno de baixa",
    "recorrencia": "Recorrência",
}

_ALIASES_TIPO = {
    "nota": "Nota Fiscal",
    "nf": "Nota Fiscal",
    "nfs": "Nota Fiscal",
    "nfe": "Nota Fiscal",
    "nota fiscal": "Nota Fiscal",
    "boleto": "Boleto",
    "pix": "Pix",
    "diversas": "Diversas",
    "aluguel": "Aluguel",
    "imposto": "Imposto",
    "folha pag": "Folha Pag.",
    "folha pag.": "Folha Pag.",
    "folha pagamento": "Folha Pag.",
    "folha de pagamento": "Folha Pag.",
    "folha pagto": "Folha Pag.",
    "folha de pagto": "Folha Pag.",
    "folha": "Folha Pag.",
}


def normalizar_texto(valor) -> str:
    if valor is None:
        return ""
    texto = str(valor).strip().lower()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", texto)


def normalizar_categoria(valor) -> str | None:
    if valor is None:
        return None
    texto = str(valor).strip()
    return texto or None


def somente_digitos(valor) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def normalizar_documento(valor) -> str | None:
    digitos = somente_digitos(valor)
    return digitos or None


def normalizar_tipo_documento(valor) -> str | None:
    chave = normalizar_texto(valor)
    if not chave:
        return None
    if chave in _ALIASES_TIPO:
        return _ALIASES_TIPO[chave]
    for tipo in TIPOS_DOCUMENTO:
        if normalizar_texto(tipo) == chave:
            return tipo
    return None


def normalizar_categoria_contas_pagar(valor) -> str | None:
    chave = normalizar_texto(valor)
    if not chave:
        return None
    for categoria in CATEGORIAS_CONTAS_PAGAR:
        if normalizar_texto(categoria) == chave:
            return categoria
    return None


def normalizar_forma_pagamento(valor) -> str | None:
    if valor is None:
        return None
    texto = normalizar_texto(valor)
    if not texto:
        return None
    return texto if texto in FORMAS_PAGAMENTO else None


def rotulo_acao(acao: str | None) -> str:
    if not acao:
        return "-"
    return ROTULOS_ACOES.get(acao, str(acao))
