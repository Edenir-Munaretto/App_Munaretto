import io
from datetime import date, timedelta

import pymupdf
from openpyxl import load_workbook

from utils import contas_pagar_dados as dados
from utils.relatorios_contas_pagar import construir_relatorio


def _hoje():
    return dados.hoje_brasil()


def _criar_fornecedor(client, nome, cnpj):
    resp = client.post(
        "/api/contas-pagar/fornecedores/",
        json={"nome": nome, "cpf_cnpj": cnpj},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _criar_titulo(
    client, fornecedor_id, *, tipo, numero_nf, valor, vencimentos, valores, categoria="MATERIAL OBRAS"
):
    resp = client.post(
        "/api/contas-pagar/",
        json={
            "fornecedor_id": fornecedor_id,
            "tipo_documento": tipo,
            "numero_nf": numero_nf,
            "data_emissao": _hoje().isoformat(),
            "descricao": "Título de teste",
            "categoria": categoria,
            "valor_total": valor,
            "desconto": 0,
            "data_vencimento": vencimentos[0],
            "parcelas": [
                {"numero": i + 1, "data_vencimento": v, "valor": val}
                for i, (v, val) in enumerate(zip(vencimentos, valores, strict=True))
            ],
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _baixar(client, titulo, parcela_indice, *, valor_pago, juros=0, multa=0, desconto=0, forma="pix", chave="k"):
    parcela = titulo["parcelas"][parcela_indice]
    resp = client.post(
        f"/api/contas-pagar/{titulo['id']}/baixas",
        json={
            "parcela_id": parcela["id"],
            "data_pagamento": _hoje().isoformat(),
            "valor_pago": valor_pago,
            "juros": juros,
            "multa": multa,
            "desconto": desconto,
            "forma_pagamento": forma,
            "idempotency_key": chave,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _seed_relatorios(client):
    hoje = _hoje()
    f1 = _criar_fornecedor(client, "Fornecedor Alfa", "10.111.222/0001-33")
    f2 = _criar_fornecedor(client, "Fornecedor Beta", "20.222.333/0001-44")

    t1 = _criar_titulo(
        client,
        f1["id"],
        tipo="Nota Fiscal",
        numero_nf="1001",
        valor=300.0,
        vencimentos=[
            (hoje - timedelta(days=40)).isoformat(),
            (hoje - timedelta(days=5)).isoformat(),
            (hoje + timedelta(days=3)).isoformat(),
        ],
        valores=[100.0, 100.0, 100.0],
    )
    t2 = _criar_titulo(
        client,
        f2["id"],
        tipo="Boleto",
        numero_nf=None,
        valor=200.0,
        vencimentos=[(hoje + timedelta(days=20)).isoformat()],
        valores=[200.0],
    )
    t3 = _criar_titulo(
        client,
        f1["id"],
        tipo="Boleto",
        numero_nf=None,
        valor=150.0,
        vencimentos=[(hoje + timedelta(days=60)).isoformat()],
        valores=[150.0],
    )
    t4 = _criar_titulo(
        client,
        f2["id"],
        tipo="Diversas",
        numero_nf=None,
        valor=500.0,
        vencimentos=[(hoje + timedelta(days=10)).isoformat()],
        valores=[500.0],
    )
    t5 = _criar_titulo(
        client,
        f1["id"],
        tipo="Boleto",
        numero_nf=None,
        valor=80.0,
        vencimentos=[hoje.isoformat()],
        valores=[80.0],
    )

    cancelado = client.request("DELETE", f"/api/contas-pagar/{t4['id']}", json={"motivo": "Duplicado"})
    assert cancelado.status_code == 200, cancelado.text
    _baixar(client, t2, 0, valor_pago=50.0, juros=5.0, multa=2.0, desconto=10.0, forma="pix", chave="b-t2")
    _baixar(client, t3, 0, valor_pago=150.0, forma="boleto", chave="b-t3")

    template = client.post(
        "/api/contas-pagar/recorrencias/",
        json={
            "fornecedor_id": f1["id"],
            "tipo_documento": "Aluguel",
            "descricao": "Aluguel da sede",
            "categoria": "PROJETOS",
            "valor": 99.0,
            "dia_vencimento": 10,
        },
    )
    assert template.status_code == 201, template.text
    return {"f1": f1, "f2": f2, "t1": t1, "t2": t2, "t3": t3, "t4": t4, "t5": t5}


def _resumo_map(payload):
    return {item["rotulo"]: item["valor"] for item in payload["resumo"]}


def _texto_pdf(resp):
    doc = pymupdf.open(stream=resp.content, filetype="pdf")
    return "\n".join(pagina.get_text() for pagina in doc)


def test_posicao_a_vencer_vencidas_e_previsao(contas_pagar_client, db_fake):
    client = contas_pagar_client
    _seed_relatorios(client)

    posicao = construir_relatorio("posicao_aberta", db_fake, {}, "fin@teste.com")
    resumo = _resumo_map(posicao)
    assert resumo["Total em aberto"] == 520.0
    assert resumo["Parcelas em aberto"] == 5
    assert resumo["Títulos em aberto"] == 3
    assert resumo["Valor vencido"] == 200.0
    assert resumo["Parcelas vencidas"] == 2
    assert resumo["Vence hoje"] == 80.0
    assert resumo["Próximos 7 dias"] == 100.0
    aging = {linha["faixa"]: linha for linha in posicao["secoes"][0]["linhas"]}
    assert aging["1-30 dias"]["valor"] == 100.0
    assert aging["1-30 dias"]["parcelas"] == 1
    assert aging["31-60 dias"]["valor"] == 100.0
    assert aging["Acima de 90 dias"]["valor"] == 0.0
    assert posicao["secoes"][1]["linhas"][0]["fornecedor"] == "Fornecedor Alfa"
    assert posicao["secoes"][1]["linhas"][0]["saldo"] == 380.0

    a_vencer = construir_relatorio("contas_a_vencer", db_fake, {}, "fin@teste.com")
    resumo = _resumo_map(a_vencer)
    assert resumo["Total a vencer no período"] == 320.0
    assert resumo["Parcelas"] == 3
    assert resumo["Títulos"] == 3
    assert resumo["Vence hoje"] == 80.0
    assert resumo["Próximos 7 dias"] == 100.0
    assert a_vencer["secoes"][0]["titulo"] == "POR VENCIMENTO"
    agrupado = construir_relatorio("contas_a_vencer", db_fake, {"agrupar_por": "fornecedor"}, "fin@teste.com")
    assert agrupado["secoes"][0]["titulo"] == "POR FORNECEDOR"
    assert _resumo_map(agrupado)["Total a vencer no período"] == 320.0

    vencidas = construir_relatorio("contas_vencidas", db_fake, {}, "fin@teste.com")
    resumo = _resumo_map(vencidas)
    assert resumo["Total vencido"] == 200.0
    assert resumo["Parcelas vencidas"] == 2
    assert resumo["Títulos"] == 1
    assert resumo["Maior atraso (dias)"] == 40
    faixas = {linha["faixa"]: linha for linha in vencidas["secoes"][0]["linhas"]}
    assert faixas["1-30 dias"]["valor"] == 100.0
    assert faixas["31-60 dias"]["valor"] == 100.0

    previsao = construir_relatorio("previsao_saidas", db_fake, {}, "fin@teste.com")
    resumo = _resumo_map(previsao)
    assert resumo["Total previsto"] == 320.0
    assert resumo["Parcelas previstas"] == 3
    assert previsao["secoes"][0]["titulo"] == "PREVISÃO POR SEMANA"
    assert sum(linha["valor"] for linha in previsao["secoes"][0]["linhas"]) == 320.0
    meses = construir_relatorio("previsao_saidas", db_fake, {"agrupamento": "mes"}, "fin@teste.com")
    assert meses["secoes"][0]["titulo"] == "PREVISÃO POR MÊS"
    assert sum(linha["valor"] for linha in meses["secoes"][0]["linhas"]) == 320.0

    com_vencidas = construir_relatorio(
        "previsao_saidas", db_fake, {"incluir_vencidas": True}, "fin@teste.com"
    )
    resumo = _resumo_map(com_vencidas)
    assert resumo["Total previsto"] == 320.0
    assert resumo["Vencidas (bloco separado)"] == 200.0
    assert any(secao["titulo"].startswith("VENCIDAS") for secao in com_vencidas["secoes"])


def test_contas_pagas_por_fornecedor_resumo_periodo_recorrencias_e_auditoria(contas_pagar_client, db_fake):
    client = contas_pagar_client
    _seed_relatorios(client)
    hoje = _hoje()

    pagas = construir_relatorio("contas_pagas", db_fake, {}, "fin@teste.com")
    resumo = _resumo_map(pagas)
    assert resumo["Total desembolsado"] == 207.0
    assert resumo["Principal pago"] == 200.0
    assert resumo["Juros"] == 5.0
    assert resumo["Multa"] == 2.0
    assert resumo["Descontos"] == 10.0
    assert resumo["Quantidade de baixas"] == 2
    assert len(pagas["secoes"][1]["linhas"]) == 2
    por_forma = construir_relatorio(
        "contas_pagas", db_fake, {"agrupar_por": "forma_pagamento"}, "fin@teste.com"
    )
    assert por_forma["secoes"][0]["titulo"] == "POR FORMA DE PAGAMENTO"
    assert len(por_forma["secoes"][0]["linhas"]) == 2
    por_dia = construir_relatorio("contas_pagas", db_fake, {"agrupar_por": "dia"}, "fin@teste.com")
    assert por_dia["secoes"][0]["linhas"][0]["grupo"] == hoje

    fornecedor = construir_relatorio("por_fornecedor", db_fake, {}, "fin@teste.com")
    resumo = _resumo_map(fornecedor)
    assert resumo["Fornecedores com movimento"] == 2
    assert resumo["Total em aberto"] == 520.0
    assert resumo["Vencido"] == 200.0
    assert resumo["A vencer"] == 320.0
    assert resumo["Principal pago no período"] == 200.0
    assert resumo["Total desembolsado"] == 207.0
    linhas = {linha["fornecedor"]: linha for linha in fornecedor["secoes"][0]["linhas"]}
    assert linhas["Fornecedor Alfa"]["aberto"] == 380.0
    assert linhas["Fornecedor Beta"]["aberto"] == 140.0
    assert linhas["Fornecedor Beta"]["desembolso"] == 57.0

    detalhado = construir_relatorio(
        "por_fornecedor", db_fake, {"fornecedor_id": 2}, "fin@teste.com"
    )
    assert any(secao["titulo"].startswith("EM ABERTO") for secao in detalhado["secoes"])
    assert any(secao["titulo"].startswith("PAGAMENTOS NO PERÍODO") for secao in detalhado["secoes"])

    de = (hoje - timedelta(days=90)).isoformat()
    ate = (hoje + timedelta(days=90)).isoformat()
    periodo = construir_relatorio(
        "resumo_periodo", db_fake, {"data_de": de, "data_ate": ate}, "fin@teste.com"
    )
    resumo = _resumo_map(periodo)
    assert resumo["Vencimentos no período"] == 730.0
    assert resumo["Saldo atual dos vencimentos"] == 520.0
    assert resumo["Pagamentos no período"] == 207.0
    assert resumo["Principal pago no período"] == 200.0
    assert resumo["Títulos lançados"] == 4
    assert resumo["Valor lançado"] == 730.0
    assert resumo["Cancelamentos"] == 1
    assert resumo["Posição atual em aberto"] == 520.0
    assert resumo["Vencido hoje"] == 200.0
    assert any("não constitui balanço contábil retroativo" in nota for nota in periodo["notas"])
    titulos_secao = next(s for s in periodo["secoes"] if s["titulo"].startswith("CANCELAMENTOS"))
    assert titulos_secao["linhas"][0]["codigo"] == "CP-" + str(hoje.year) + "-0004"

    rec = construir_relatorio("recorrencias", db_fake, {"mes": "2026-02"}, "fin@teste.com")
    assert _resumo_map(rec)["Templates ativos"] == 1
    assert _resumo_map(rec)["Pendentes no mês"] == 1
    linha_rec = rec["secoes"][0]["linhas"][0]
    assert linha_rec["situacao"] == "Pendente"
    gerado = client.post("/api/contas-pagar/recorrencias/gerar", params={"mes": "2026-02"})
    assert gerado.status_code == 200
    rec = construir_relatorio("recorrencias", db_fake, {"mes": "2026-02"}, "fin@teste.com")
    assert _resumo_map(rec)["Títulos gerados"] == 1
    assert rec["secoes"][0]["linhas"][0]["situacao"] == "Gerado"

    auditoria = construir_relatorio(
        "auditoria",
        db_fake,
        {"data_de": "2020-01-01", "data_ate": "2030-12-31"},
        "fin@teste.com",
    )
    assert _resumo_map(auditoria)["Total de ações"] >= 8
    acoes = {linha["acao"] for linha in auditoria["secoes"][1]["linhas"]}
    assert {"Criação", "Baixa"} <= acoes
    somente_baixas = construir_relatorio(
        "auditoria",
        db_fake,
        {"data_de": "2020-01-01", "data_ate": "2030-12-31", "acao": "baixa"},
        "fin@teste.com",
    )
    assert _resumo_map(somente_baixas)["Total de ações"] == 2


def test_endpoints_pdf_e_xlsx_para_todos_os_tipos(contas_pagar_client):
    client = contas_pagar_client
    _seed_relatorios(client)
    hoje = _hoje()
    de = (hoje - timedelta(days=90)).isoformat()
    ate = (hoje + timedelta(days=90)).isoformat()
    comuns = {
        "posicao_aberta": {},
        "contas_a_vencer": {},
        "contas_vencidas": {},
        "previsao_saidas": {"incluir_vencidas": "true"},
        "contas_pagas": {},
        "por_fornecedor": {"fornecedor_id": 1},
        "resumo_periodo": {"data_de": de, "data_ate": ate},
        "recorrencias": {"mes": "2026-03"},
        "auditoria": {"data_de": de, "data_ate": ate},
    }
    for tipo, params in comuns.items():
        pdf = client.get(f"/api/contas-pagar/relatorios/{tipo}", params={**params, "formato": "pdf"})
        assert pdf.status_code == 200, f"{tipo}: {pdf.text}"
        assert pdf.headers["content-type"].startswith("application/pdf")
        assert f"contas_pagar_{tipo}_" in pdf.headers.get("content-disposition", "")
        assert pdf.content.startswith(b"%PDF")
        texto = _texto_pdf(pdf)
        assert "RESUMO" in texto
        assert "PARÂMETROS" in texto

        xlsx = client.get(f"/api/contas-pagar/relatorios/{tipo}", params={**params, "formato": "xlsx"})
        assert xlsx.status_code == 200, f"{tipo}: {xlsx.text}"
        assert f"contas_pagar_{tipo}_" in xlsx.headers.get("content-disposition", "")
        wb = load_workbook(io.BytesIO(xlsx.content))
        assert wb["Resumo"]["A1"].value
        assert len(wb.sheetnames) >= 2


def test_relatorios_filtram_multiplas_categorias(contas_pagar_client, db_fake):
    client = contas_pagar_client
    hoje = _hoje()
    fornecedor = _criar_fornecedor(client, "Fornecedor Multi", "30.444.555/0001-66")
    for numero, valor, categoria in [
        ("3001", 100.0, "MECANICA"),
        ("3002", 200.0, "COMBUSTIVEL"),
        ("3003", 300.0, "BORRACHARIA"),
    ]:
        _criar_titulo(
            client,
            fornecedor["id"],
            tipo="Nota Fiscal",
            numero_nf=numero,
            valor=valor,
            vencimentos=[(hoje + timedelta(days=5)).isoformat()],
            valores=[valor],
            categoria=categoria,
        )

    duas = construir_relatorio(
        "posicao_aberta", db_fake, {"categoria": ["MECANICA", "COMBUSTIVEL"]}, "fin@teste.com"
    )
    resumo = _resumo_map(duas)
    assert resumo["Total em aberto"] == 300.0
    assert resumo["Títulos em aberto"] == 2
    filtros = {item["rotulo"]: item["valor"] for item in duas["filtros"]}
    assert filtros["Categoria"] == "MECANICA, COMBUSTIVEL"

    uma = construir_relatorio("posicao_aberta", db_fake, {"categoria": "MECANICA"}, "fin@teste.com")
    assert _resumo_map(uma)["Total em aberto"] == 100.0

    # Recorrências e auditoria também usam o filtro múltiplo.
    template = client.post(
        "/api/contas-pagar/recorrencias/",
        json={
            "fornecedor_id": fornecedor["id"],
            "tipo_documento": "Aluguel",
            "descricao": "Recorrência multi",
            "categoria": "MECANICA",
            "valor": 50.0,
            "dia_vencimento": 10,
        },
    )
    assert template.status_code == 201, template.text
    rec_duas = construir_relatorio(
        "recorrencias",
        db_fake,
        {"mes": "2026-02", "categoria": ["MECANICA", "COMBUSTIVEL"]},
        "fin@teste.com",
    )
    assert _resumo_map(rec_duas)["Templates ativos"] == 1
    rec_outra = construir_relatorio(
        "recorrencias", db_fake, {"mes": "2026-02", "categoria": ["COMBUSTIVEL"]}, "fin@teste.com"
    )
    assert _resumo_map(rec_outra)["Templates ativos"] == 0

    auditoria = construir_relatorio(
        "auditoria",
        db_fake,
        {"data_de": "2020-01-01", "data_ate": "2030-12-31", "categoria": ["MECANICA", "COMBUSTIVEL"]},
        "fin@teste.com",
    )
    assert _resumo_map(auditoria)["Total de ações"] == 2

    # Endpoint aceita parâmetro repetido (?categoria=A&categoria=B).
    resp = client.get(
        "/api/contas-pagar/relatorios/posicao_aberta",
        params=[
            ("formato", "xlsx"),
            ("categoria", "MECANICA"),
            ("categoria", "COMBUSTIVEL"),
        ],
    )
    assert resp.status_code == 200, resp.text
    wb = load_workbook(io.BytesIO(resp.content))
    assert wb["Resumo"]["A1"].value


def test_relatorio_sem_dados_e_parametros_invalidos(contas_pagar_client, materiais_client):
    client = contas_pagar_client
    vazio = client.get("/api/contas-pagar/relatorios/posicao_aberta", params={"formato": "pdf"})
    assert vazio.status_code == 200
    assert "Nenhum registro" in _texto_pdf(vazio) or "Nenhum" in _texto_pdf(vazio)
    xlsx = client.get("/api/contas-pagar/relatorios/posicao_aberta", params={"formato": "xlsx"})
    assert xlsx.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx.content))
    assert "Parcelas em aberto" in [wb["Resumo"].cell(row=r, column=1).value for r in range(1, 40)]

    assert client.get("/api/contas-pagar/relatorios/invalido").status_code == 422
    assert client.get("/api/contas-pagar/relatorios/posicao_aberta", params={"formato": "xml"}).status_code == 422
    assert client.get(
        "/api/contas-pagar/relatorios/contas_a_vencer",
        params={"vencimento_de": "data-ruim"},
    ).status_code == 422
    assert client.get(
        "/api/contas-pagar/relatorios/contas_a_vencer",
        params={"vencimento_de": (_hoje() - timedelta(days=1)).isoformat()},
    ).status_code == 400
    hoje = _hoje()
    assert client.get(
        "/api/contas-pagar/relatorios/contas_a_vencer",
        params={
            "vencimento_de": hoje.isoformat(),
            "vencimento_ate": (hoje - timedelta(days=2)).isoformat(),
        },
    ).status_code == 400
    assert client.get(
        "/api/contas-pagar/relatorios/contas_pagas", params={"agrupar_por": "invalido"}
    ).status_code == 422
    assert client.get(
        "/api/contas-pagar/relatorios/recorrencias", params={"mes": "2026-13"}
    ).status_code == 422

    negado = materiais_client.get("/api/contas-pagar/relatorios/posicao_aberta")
    assert negado.status_code == 403


def test_lembretes_contas_pagar_idempotentes_e_por_permissao(contas_pagar_client, db_fake):
    from routers.notificacoes import _gerar_lembretes_contas_pagar

    client = contas_pagar_client
    hoje = _hoje()
    fornecedor = _criar_fornecedor(client, "Fornecedor Lembrete", "40.555.666/0001-77")
    _criar_titulo(
        client,
        fornecedor["id"],
        tipo="Boleto",
        numero_nf=None,
        valor=100.0,
        vencimentos=[(hoje - timedelta(days=2)).isoformat()],
        valores=[100.0],
    )
    _criar_titulo(
        client,
        fornecedor["id"],
        tipo="Boleto",
        numero_nf=None,
        valor=50.0,
        vencimentos=[(hoje + timedelta(days=3)).isoformat()],
        valores=[50.0],
    )
    _gerar_lembretes_contas_pagar(db_fake)
    notificacoes = [n for n in db_fake._dados["notificacoes"] if n.get("tipo") == "contas_pagar"]
    assert len(notificacoes) == 1
    assert notificacoes[0]["destinatario"] == "contas.pagar@munaretto.com"
    assert "1 parcela(s) vencida(s)" in notificacoes[0]["mensagem"]
    assert "1 parcela(s) vencendo" in notificacoes[0]["mensagem"]
    _gerar_lembretes_contas_pagar(db_fake)
    assert len([n for n in db_fake._dados["notificacoes"] if n.get("tipo") == "contas_pagar"]) == 1


def test_fuso_brasilia_nos_limites_de_hoje(contas_pagar_client, db_fake, monkeypatch):
    client = contas_pagar_client
    fixo = date(2026, 10, 15)
    monkeypatch.setattr(dados, "hoje_brasil", lambda: fixo)
    f = _criar_fornecedor(client, "Fornecedor Fuso", "30.333.444/0001-55")
    _criar_titulo(
        client,
        f["id"],
        tipo="Boleto",
        numero_nf=None,
        valor=100.0,
        vencimentos=[fixo.isoformat()],
        valores=[100.0],
    )
    _criar_titulo(
        client,
        f["id"],
        tipo="Boleto",
        numero_nf=None,
        valor=50.0,
        vencimentos=[(fixo + timedelta(days=1)).isoformat()],
        valores=[50.0],
    )
    resumo = client.get("/api/contas-pagar/resumo").json()
    assert resumo["vence_hoje"]["valor"] == 100.0
    assert resumo["proximos_7_dias"]["valor"] == 50.0
    assert resumo["atrasados"]["valor"] == 0.0
    payload = construir_relatorio("posicao_aberta", db_fake, {}, "fin@teste.com")
    assert _resumo_map(payload)["Vence hoje"] == 100.0
    assert _resumo_map(payload)["Total em aberto"] == 150.0
    assert db_fake._dados["contas_pagar"][0]["codigo"] == "CP-2026-0001"
