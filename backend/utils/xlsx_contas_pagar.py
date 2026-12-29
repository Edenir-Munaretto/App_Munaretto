import io
import re
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from utils.date_helpers import agora_fuso_brasil, em_fuso_brasil

FONTE_CABECALHO = Font(bold=True, color="FFFFFF")
FILL_CABECALHO = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
FILL_TOTAL = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
FILL_TITULO = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
BORDA = Border(*[Side(style="thin", color="CBD5E1")] * 4)
FORMATOS = {
    "moeda": '[$R$-pt-BR] #,##0.00',
    "data": "DD/MM/YYYY",
    "datahora": "DD/MM/YYYY HH:MM",
    "inteiro": "0",
}


def _valor_celula(valor, tipo: str):
    if valor is None or valor == "":
        return None
    if tipo == "moeda":
        try:
            return float(valor)
        except (TypeError, ValueError):
            return valor
    if tipo == "inteiro":
        try:
            return int(valor)
        except (TypeError, ValueError):
            return valor
    if tipo == "data":
        if isinstance(valor, datetime):
            return valor.date()
        if isinstance(valor, date):
            return valor
        try:
            return date.fromisoformat(str(valor)[:10])
        except ValueError:
            return str(valor)
    if tipo == "datahora":
        if isinstance(valor, datetime):
            dt = em_fuso_brasil(valor) or valor
            return dt.replace(tzinfo=None)
        dt = em_fuso_brasil(str(valor))
        if dt is not None:
            return dt.replace(tzinfo=None)
        return str(valor)
    return str(valor)


def _nome_aba(titulo: str, usados: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\]", " ", titulo or "Seção")
    base = re.sub(r"\s+", " ", base).strip() or "Seção"
    base = base[:31]
    nome = base
    contador = 2
    while nome.lower() in usados:
        sufixo = f" ({contador})"
        nome = f"{base[: 31 - len(sufixo)]}{sufixo}"
        contador += 1
    usados.add(nome.lower())
    return nome


def _estilizar_cabecalho(ws, linha: int, colunas: list[dict]) -> None:
    for indice, coluna in enumerate(colunas, start=1):
        celula = ws.cell(row=linha, column=indice, value=coluna["rotulo"])
        celula.font = FONTE_CABECALHO
        celula.fill = FILL_CABECALHO
        celula.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        celula.border = BORDA


def _preencher_linha(ws, linha: int, colunas: list[dict], valores: dict, negrito: bool = False) -> None:
    for indice, coluna in enumerate(colunas, start=1):
        tipo = coluna.get("tipo") or "texto"
        valor = _valor_celula(valores.get(coluna["chave"]), tipo)
        celula = ws.cell(row=linha, column=indice, value=valor)
        celula.border = BORDA
        celula.alignment = Alignment(
            horizontal="right" if tipo in ("moeda", "inteiro") else "left",
            vertical="top",
            wrap_text=tipo == "texto",
        )
        if tipo in FORMATOS:
            celula.number_format = FORMATOS[tipo]
        if negrito:
            celula.font = Font(bold=True)


def _largura_colunas(ws, colunas: list[dict]) -> None:
    for indice, coluna in enumerate(colunas, start=1):
        largura = max(10.0, min(52.0, float(coluna.get("largura") or 12) * 0.55 + 4))
        ws.column_dimensions[ws.cell(row=1, column=indice).column_letter].width = largura


def _aba_resumo(wb: Workbook, payload: dict) -> None:
    ws = wb.active
    ws.title = "Resumo"
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 78

    ws["A1"] = payload.get("titulo") or "Relatório"
    ws["A1"].font = Font(bold=True, size=14, color="0F172A")
    ws["A2"] = payload.get("subtitulo") or "Munaretto & Co. - Contas a Pagar"
    ws["A2"].font = Font(size=10, color="475569")

    metadados = [
        ("Base de dados", payload.get("base_data") or "-"),
        ("Emitido por", payload.get("gerado_por") or "-"),
        ("Gerado em", agora_fuso_brasil().strftime("%d/%m/%Y %H:%M")),
    ]
    linha = 4
    for rotulo, valor in metadados:
        ws.cell(row=linha, column=1, value=rotulo).font = Font(bold=True, color="475569")
        ws.cell(row=linha, column=2, value=valor)
        linha += 1

    linha += 1
    ws.cell(row=linha, column=1, value="PARÂMETROS").font = Font(bold=True, color="0F172A")
    ws.cell(row=linha, column=1).fill = FILL_TITULO
    ws.cell(row=linha, column=2).fill = FILL_TITULO
    linha += 1
    for item in payload.get("filtros") or []:
        ws.cell(row=linha, column=1, value=item.get("rotulo")).font = Font(bold=True, color="475569")
        ws.cell(row=linha, column=2, value=item.get("valor"))
        linha += 1

    linha += 1
    ws.cell(row=linha, column=1, value="RESUMO").font = Font(bold=True, color="0F172A")
    ws.cell(row=linha, column=1).fill = FILL_TITULO
    ws.cell(row=linha, column=2).fill = FILL_TITULO
    linha += 1
    ws.cell(row=linha, column=1, value="Indicador").font = FONTE_CABECALHO
    ws.cell(row=linha, column=1).fill = FILL_CABECALHO
    ws.cell(row=linha, column=2, value="Valor").font = FONTE_CABECALHO
    ws.cell(row=linha, column=2).fill = FILL_CABECALHO
    linha += 1
    for item in payload.get("resumo") or []:
        tipo = item.get("tipo") or "texto"
        ws.cell(row=linha, column=1, value=item.get("rotulo")).border = BORDA
        celula = ws.cell(row=linha, column=2, value=_valor_celula(item.get("valor"), tipo))
        celula.border = BORDA
        if tipo == "moeda":
            celula.number_format = FORMATOS["moeda"]
            celula.alignment = Alignment(horizontal="right")
        elif tipo == "inteiro":
            celula.number_format = FORMATOS["inteiro"]
            celula.alignment = Alignment(horizontal="right")
        linha += 1

    notas = payload.get("notas") or []
    if notas:
        linha += 1
        ws.cell(row=linha, column=1, value="OBSERVAÇÕES").font = Font(bold=True, color="0F172A")
        ws.cell(row=linha, column=1).fill = FILL_TITULO
        ws.cell(row=linha, column=2).fill = FILL_TITULO
        linha += 1
        for nota in notas:
            celula = ws.cell(row=linha, column=1, value=f"- {nota}")
            celula.alignment = Alignment(wrap_text=True, vertical="top")
            linha += 1

    ws.freeze_panes = "A4"


def _aba_secao(wb: Workbook, secao: dict, usados: set[str]) -> None:
    ws = wb.create_sheet(title=_nome_aba(secao.get("titulo") or "Seção", usados))
    colunas = secao.get("colunas") or []
    ws.cell(row=1, column=1, value=secao.get("titulo") or "Seção").font = Font(bold=True, size=12, color="0F172A")
    ws.cell(row=1, column=1).fill = FILL_TITULO
    for indice in range(2, len(colunas) + 1):
        ws.cell(row=1, column=indice).fill = FILL_TITULO

    linha_cabecalho = 3
    _estilizar_cabecalho(ws, linha_cabecalho, colunas)
    linha = linha_cabecalho + 1
    linhas = secao.get("linhas") or []
    for item in linhas:
        _preencher_linha(ws, linha, colunas, item)
        linha += 1
    ultima_linha_dados = linha - 1

    totais = secao.get("totais") or {}
    if totais and colunas:
        valores_total = {colunas[0]["chave"]: "TOTAL"}
        for coluna in colunas[1:]:
            if coluna["chave"] in totais:
                valores_total[coluna["chave"]] = totais[coluna["chave"]]
        _preencher_linha(ws, linha, colunas, valores_total, negrito=True)
        for indice in range(1, len(colunas) + 1):
            ws.cell(row=linha, column=indice).fill = FILL_TOTAL
        linha += 1

    ws.freeze_panes = ws.cell(row=linha_cabecalho + 1, column=1).coordinate
    if colunas:
        ultima_coluna = ws.cell(row=linha_cabecalho, column=len(colunas)).column_letter
        if ultima_linha_dados >= linha_cabecalho:
            ws.auto_filter.ref = f"A{linha_cabecalho}:{ultima_coluna}{ultima_linha_dados}"
        _largura_colunas(ws, colunas)
    ws.row_dimensions[linha_cabecalho].height = 24


def gerar_xlsx_relatorio(payload: dict) -> bytes:
    wb = Workbook()
    _aba_resumo(wb, payload)
    usados = {"resumo"}
    for secao in payload.get("secoes") or []:
        _aba_secao(wb, secao, usados)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
