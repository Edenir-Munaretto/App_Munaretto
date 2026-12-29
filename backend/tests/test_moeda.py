"""Formatação de moeda brasileira (R$) em helpers, PDFs e XLSX."""

from decimal import Decimal

import pymupdf

from utils.moeda import formatar_moeda_br
from utils.pdf_contas_pagar import _fmt_moeda


def test_formatar_moeda_br():
    assert formatar_moeda_br(1234.5) == "R$ 1.234,50"
    assert formatar_moeda_br(Decimal("0")) == "R$ 0,00"
    assert formatar_moeda_br(-1234.5) == "-R$ 1.234,50"
    assert formatar_moeda_br(None) == "-"
    assert formatar_moeda_br("") == "-"
    assert formatar_moeda_br("1.234,56") == "R$ 1.234,56"
    assert formatar_moeda_br("abc") == "abc"
    # Compatível com o formatador dos PDFs de Contas a Pagar.
    assert _fmt_moeda(1000) == "R$ 1.000,00"
    assert _fmt_moeda(None) == "-"


def test_pdf_fluxo_caixa_formata_valores_em_reais():
    from utils.pdf_generator import gerar_pdf_mensal

    caminho = gerar_pdf_mensal(
        "Janeiro/2026",
        {
            "Rendimento Usina 01": 1234.5,
            "Rendimento Usina 02": 0,
            "Rendimento Usina 03": 500.0,
        },
        {"Contabilidade": 300.25, "Internet": 100.0},
        -1234.5,
        nome_arquivo="teste_moeda_fluxo.pdf",
    )
    doc = pymupdf.open(caminho)
    try:
        texto = "\n".join(pagina.get_text() for pagina in doc)
    finally:
        doc.close()
    assert "R$ 1.234,50" in texto
    assert "R$ 1.734,50" in texto
    assert "R$ 400,25" in texto
    assert "-R$ 1.234,50" in texto
    assert "R$ -" not in texto
