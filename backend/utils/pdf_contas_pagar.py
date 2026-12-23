from utils.date_helpers import em_fuso_brasil
from utils.pdf_base import RelatorioBase, _novo_caminho_temp, _txt


class _RelatorioContasPagar(RelatorioBase):
    pass


def _fmt_moeda(valor) -> str:
    if valor is None or valor == "":
        return "-"
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return str(valor)
    texto = f"{numero:,.2f}"
    return "R$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt_data(valor) -> str:
    if valor is None or valor == "":
        return "-"
    if hasattr(valor, "strftime"):
        return valor.strftime("%d/%m/%Y")
    texto = str(valor)
    if len(texto) >= 10 and texto[4] == "-" and texto[7] == "-":
        return f"{texto[8:10]}/{texto[5:7]}/{texto[0:4]}"
    return texto


def _fmt_datahora(valor) -> str:
    if valor is None or valor == "":
        return "-"
    if isinstance(valor, str):
        dt = em_fuso_brasil(valor)
        if dt is not None:
            return dt.strftime("%d/%m/%Y %H:%M")
        return valor
    dt = em_fuso_brasil(valor)
    if dt is not None:
        return dt.strftime("%d/%m/%Y %H:%M")
    return str(valor)


def _fmt_valor(valor, tipo: str) -> str:
    if tipo == "moeda":
        return _fmt_moeda(valor)
    if tipo == "data":
        return _fmt_data(valor)
    if tipo == "datahora":
        return _fmt_datahora(valor)
    if tipo == "inteiro":
        if valor is None or valor == "":
            return "-"
        try:
            return str(int(valor))
        except (TypeError, ValueError):
            return str(valor)
    if valor is None or valor == "":
        return "-"
    return str(valor)


def _desenhar_resumo_em_colunas(pdf: RelatorioBase, itens: list[dict], colunas: int = 3) -> None:
    if not itens:
        return
    disponivel = pdf.w - pdf.l_margin - pdf.r_margin
    largura_coluna = disponivel / colunas
    x_inicio = pdf.l_margin
    altura_rotulo = 5.0
    altura_valor = 4.8
    espacamento = 2.0

    for inicio in range(0, len(itens), colunas):
        grupo = itens[inicio : inicio + colunas]
        pdf.set_font("Arial", "B", 9.5)
        valores = [
            pdf._quebrar_texto(
                _txt(item.get("valor") if item.get("valor") is not None else "-"),
                largura_coluna - 4,
            )
            for item in grupo
        ]
        altura = altura_rotulo + max(len(partes) for partes in valores) * altura_valor + 3.5
        y_topo = pdf.get_y()
        if y_topo + altura > pdf.page_break_trigger - 2:
            pdf.add_page()
            y_topo = pdf.get_y()

        largura_total = largura_coluna * len(grupo)
        pdf.set_fill_color(248, 250, 252)
        pdf.set_draw_color(203, 213, 225)
        pdf.set_line_width(0.25)
        pdf.rect(x_inicio, y_topo, largura_total, altura, "DF")
        x_sep = x_inicio
        for _ in grupo[:-1]:
            x_sep += largura_coluna
            pdf.line(x_sep, y_topo, x_sep, y_topo + altura)

        for indice, item in enumerate(grupo):
            x = x_inicio + indice * largura_coluna
            pdf.set_xy(x, y_topo + 1.5)
            pdf.set_font("Arial", "B", 7)
            pdf.set_text_color(100, 116, 139)
            pdf.cell(largura_coluna, 4, f" {_txt(str(item.get('rotulo') or '').upper())}")

            pdf.set_font("Arial", "B", 9.5)
            pdf.set_text_color(15, 23, 42)
            for linha, parte in enumerate(valores[indice]):
                pdf.set_xy(x, y_topo + altura_rotulo + 1.5 + linha * altura_valor)
                pdf.cell(largura_coluna, altura_valor, f" {parte}")

        pdf.set_y(y_topo + altura + espacamento)

    pdf.set_draw_color(15, 23, 42)
    pdf.set_text_color(15, 23, 42)
    pdf.set_x(pdf.l_margin)


def gerar_pdf_relatorio(payload: dict) -> str:
    pdf = _RelatorioContasPagar(orientation=payload.get("orientacao") or "landscape", unit="mm", format="A4")
    pdf.titulo_documento = payload.get("titulo") or "RELATÓRIO"
    pdf.subtitulo_documento = payload.get("subtitulo") or "Munaretto & Co. - Contas a Pagar"
    pdf.set_margins(10, 10, 10)
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    parametros = [
        *(payload.get("filtros") or []),
        {"rotulo": "Base de dados", "valor": payload.get("base_data")},
        {"rotulo": "Emitido por", "valor": payload.get("gerado_por")},
    ]
    pdf._titulo_secao("PARÂMETROS")
    _desenhar_resumo_em_colunas(pdf, parametros, 3)

    resumo = [
        {"rotulo": item.get("rotulo"), "valor": _fmt_valor(item.get("valor"), item.get("tipo") or "texto")}
        for item in (payload.get("resumo") or [])
    ]
    pdf._titulo_secao("RESUMO")
    _desenhar_resumo_em_colunas(pdf, resumo, 3)

    notas = payload.get("notas") or []
    if notas:
        pdf._titulo_secao("OBSERVAÇÕES")
        pdf.set_font("Arial", "", 8.5)
        pdf.set_text_color(71, 85, 105)
        for nota in notas:
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 5, f"- {_txt(nota)}")
        pdf.set_text_color(15, 23, 42)

    for secao in payload.get("secoes") or []:
        pdf._titulo_secao(secao.get("titulo") or "SEÇÃO")
        colunas = secao.get("colunas") or []
        mapa_colunas = {coluna["rotulo"]: coluna["largura"] for coluna in colunas}
        linhas = []
        for linha in secao.get("linhas") or []:
            linhas.append([_fmt_valor(linha.get(coluna["chave"]), coluna.get("tipo") or "texto") for coluna in colunas])
        totais = secao.get("totais") or {}
        if totais and colunas:
            linha_total = ["TOTAL"]
            for coluna in colunas[1:]:
                chave = coluna["chave"]
                linha_total.append(
                    _fmt_valor(totais.get(chave), coluna.get("tipo") or "texto") if chave in totais else ""
                )
            linhas.append(linha_total)
        pdf._tabela(mapa_colunas, linhas)

    caminho = _novo_caminho_temp("contas_pagar_relatorio_")
    pdf.output(caminho)
    return caminho
