import hashlib
import io
from datetime import timedelta

from fastapi.testclient import TestClient
from openpyxl import Workbook

from main import app
from utils import contas_pagar_dados as dados


def _hoje():
    return dados.hoje_brasil()


def _criar_fornecedor(client, nome="Fornecedor X", cnpj="12.345.678/0001-90"):
    resp = client.post(
        "/api/contas-pagar/fornecedores/",
        json={"nome": nome, "cpf_cnpj": cnpj, "telefone": "49 9999-0000", "email": "x@example.com"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _criar_titulo(
    client,
    fornecedor_id,
    *,
    tipo="Nota Fiscal",
    numero_nf="1234",
    valor_total=1000.0,
    desconto=0.0,
    categoria="MATERIAL OBRAS",
    vencimentos=None,
    valores=None,
    parcelas=None,
):
    hoje = _hoje()
    if parcelas is None:
        vencimentos = vencimentos or [(hoje + timedelta(days=10)).isoformat()]
        valores = valores or [valor_total - desconto]
        parcelas = [
            {"numero": indice + 1, "data_vencimento": venc, "valor": valor}
            for indice, (venc, valor) in enumerate(zip(vencimentos, valores, strict=True))
        ]
    payload = {
        "fornecedor_id": fornecedor_id,
        "tipo_documento": tipo,
        "numero_nf": numero_nf,
        "data_emissao": hoje.isoformat(),
        "descricao": "Título de teste",
        "categoria": categoria,
        "valor_total": valor_total,
        "desconto": desconto,
        "data_vencimento": parcelas[0]["data_vencimento"],
        "parcelas": parcelas,
    }
    resp = client.post("/api/contas-pagar/", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_fornecedor_crud_e_cnpj_duplicado(contas_pagar_client):
    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client)
    assert fornecedor["nome"] == "Fornecedor X"

    dup = client.post(
        "/api/contas-pagar/fornecedores/",
        json={"nome": "Outro", "cpf_cnpj": "12345678000190"},
    )
    assert dup.status_code == 400

    busca = client.get("/api/contas-pagar/fornecedores/", params={"busca": "12345678000190"})
    assert busca.status_code == 200
    assert [f["id"] for f in busca.json()] == [fornecedor["id"]]

    atualizado = client.put(
        f"/api/contas-pagar/fornecedores/{fornecedor['id']}",
        json={"nome": "Fornecedor X Atualizado", "cpf_cnpj": "12.345.678/0001-90", "telefone": "49 8888-0000"},
    )
    assert atualizado.status_code == 200, atualizado.text
    assert atualizado.json()["telefone"] == "49 8888-0000"

    excluido = client.delete(f"/api/contas-pagar/fornecedores/{fornecedor['id']}")
    assert excluido.status_code == 200
    lista = client.get("/api/contas-pagar/fornecedores/")
    assert lista.json() == []
    todos = client.get("/api/contas-pagar/fornecedores/", params={"incluir_inativos": "true"})
    assert len(todos.json()) == 1


def test_criar_titulo_parcelas_codigo_paginacao_e_resumo(contas_pagar_client):
    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client)
    hoje = _hoje()
    vencimentos = [
        (hoje - timedelta(days=5)).isoformat(),
        hoje.isoformat(),
        (hoje + timedelta(days=10)).isoformat(),
    ]
    titulo = _criar_titulo(
        client,
        fornecedor["id"],
        valor_total=300.0,
        vencimentos=vencimentos,
        valores=[100.0, 100.0, 100.0],
    )
    assert titulo["codigo"] == f"CP-{hoje.year}-0001"
    assert titulo["status"] == "Vencido"
    assert titulo["em_atraso"] is True
    assert len(titulo["parcelas"]) == 3
    assert sum(p["saldo"] for p in titulo["parcelas"]) == 300.0
    assert titulo["saldo"] == 300.0

    invalido = client.post(
        "/api/contas-pagar/",
        json={
            "fornecedor_id": fornecedor["id"],
            "tipo_documento": "Boleto",
            "valor_total": 100.0,
            "parcelas": [{"data_vencimento": hoje.isoformat(), "valor": 90.0}],
        },
    )
    assert invalido.status_code == 400

    _criar_titulo(
        client,
        fornecedor["id"],
        tipo="Boleto",
        numero_nf=None,
        valor_total=200.0,
        vencimentos=[(hoje + timedelta(days=20)).isoformat()],
        valores=[200.0],
    )
    pagina = client.get("/api/contas-pagar/", params={"limit": 1, "offset": 0, "status": "Em aberto"})
    assert pagina.status_code == 200
    assert pagina.headers["x-total-count"] == "2"
    assert len(pagina.json()) == 1

    resumo = client.get("/api/contas-pagar/resumo")
    assert resumo.status_code == 200, resumo.text
    corpo = resumo.json()
    assert corpo["vence_hoje"]["valor"] == 100.0
    assert corpo["atrasados"]["valor"] == 100.0
    assert corpo["proximos_7_dias"]["valor"] == 0.0
    assert corpo["total_aberto"]["valor"] == 500.0
    assert corpo["pago_no_mes"]["valor"] == 0.0


def test_baixa_comprovante_idempotencia_edicao_e_estorno(contas_pagar_client, db_fake):
    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client, cnpj="11.222.333/0001-44")
    hoje = _hoje()
    titulo = _criar_titulo(
        client,
        fornecedor["id"],
        valor_total=1000.0,
        vencimentos=[(hoje + timedelta(days=5)).isoformat()],
        valores=[1000.0],
    )
    parcela_id = titulo["parcelas"][0]["id"]
    payload = {
        "parcela_id": parcela_id,
        "data_pagamento": hoje.isoformat(),
        "valor_pago": 400.0,
        "juros": 20.0,
        "multa": 10.0,
        "desconto": 50.0,
        "forma_pagamento": "pix",
        "observacao": "Pagamento parcial",
        "idempotency_key": "chave-individual-1",
    }
    resp = client.post(f"/api/contas-pagar/{titulo['id']}/baixas", json=payload)
    assert resp.status_code == 201, resp.text
    baixa = resp.json()
    assert baixa["valor_pago"] == 400.0
    assert baixa["desembolso"] == 430.0
    assert baixa["comprovante_id"]
    comprovantes = db_fake._dados["comprovantes"]
    assert len(comprovantes) == 1
    comp = comprovantes[0]
    assert comp["tipo_documento"] == "Diversas"
    assert comp["numero_nf"] == "1234"
    assert comp["descricao"] == "Fornecedor X · parcela 1/1"
    assert comp["valor_pago"] == 400.0
    assert comp["valor_juros"] == 30.0
    assert comp["forma_pagamento"] == "pix"
    assert comp["conta_pagar_id"] == titulo["id"]
    assert comp["conta_pagar_baixa_id"] == baixa["id"]

    repetida = client.post(f"/api/contas-pagar/{titulo['id']}/baixas", json=payload)
    assert repetida.status_code == 200
    assert repetida.json()["id"] == baixa["id"]
    assert len(db_fake._dados["contas_pagar_baixas"]) == 1
    assert len(db_fake._dados["comprovantes"]) == 1

    detalhe = client.get(f"/api/contas-pagar/{titulo['id']}").json()
    assert detalhe["status"] == "Parcial"
    assert detalhe["saldo"] == 550.0
    assert detalhe["parcelas"][0]["saldo"] == 550.0

    excesso = {**payload, "idempotency_key": "outra-chave", "valor_pago": 600.0, "desconto": 0.0}
    assert client.post(f"/api/contas-pagar/{titulo['id']}/baixas", json=excesso).status_code == 400
    negativo = {**payload, "idempotency_key": "outra-chave-2", "juros": -5.0}
    assert client.post(f"/api/contas-pagar/{titulo['id']}/baixas", json=negativo).status_code == 400

    edicao = client.put(
        f"/api/contas-pagar/baixas/{baixa['id']}",
        json={
            "data_pagamento": hoje.isoformat(),
            "valor_pago": 400.0,
            "juros": 5.0,
            "multa": 0.0,
            "desconto": 50.0,
            "forma_pagamento": "boleto",
            "observacao": "Editada",
        },
    )
    assert edicao.status_code == 200, edicao.text
    assert edicao.json()["desembolso"] == 405.0
    comp_atualizado = db_fake._dados["comprovantes"][0]
    assert comp_atualizado["valor_juros"] == 5.0
    assert comp_atualizado["forma_pagamento"] == "boleto"

    estorno = client.delete(f"/api/contas-pagar/baixas/{baixa['id']}")
    assert estorno.status_code == 200, estorno.text
    assert db_fake._dados["comprovantes"] == []
    detalhe = client.get(f"/api/contas-pagar/{titulo['id']}").json()
    assert detalhe["status"] == "Aberto"
    assert detalhe["saldo"] == 1000.0

    historico = client.get(f"/api/contas-pagar/{titulo['id']}/historico").json()
    acoes = [h["acao"] for h in historico]
    assert "baixa" in acoes
    assert "edicao_baixa" in acoes
    assert "estorno_baixa" in acoes
    detalhes_historico = "\n".join(h["detalhes"] or "" for h in historico)
    assert "R$ 1.000,00" in detalhes_historico
    assert "principal R$ 400,00" in detalhes_historico
    assert "R$ 400.00" not in detalhes_historico


def test_baixa_em_lote_valida_tudo_e_e_idempotente(contas_pagar_client, db_fake):
    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client, cnpj="22.333.444/0001-55")
    hoje = _hoje()
    titulo = _criar_titulo(
        client,
        fornecedor["id"],
        tipo="Boleto",
        numero_nf=None,
        valor_total=300.0,
        vencimentos=[
            (hoje + timedelta(days=2)).isoformat(),
            (hoje + timedelta(days=12)).isoformat(),
            (hoje + timedelta(days=22)).isoformat(),
        ],
        valores=[100.0, 100.0, 100.0],
    )
    parcelas = titulo["parcelas"]
    payload = {
        "idempotency_key": "lote-1",
        "data_pagamento": hoje.isoformat(),
        "forma_pagamento": "pix",
        "observacao": "Lote",
        "itens": [
            {"parcela_id": parcelas[0]["id"], "valor_pago": 100.0, "juros": 0, "multa": 0, "desconto": 0},
            {"parcela_id": parcelas[1]["id"], "valor_pago": 90.0, "juros": 5.0, "multa": 0, "desconto": 10.0},
        ],
    }
    resp = client.post("/api/contas-pagar/baixas/lote", json=payload)
    assert resp.status_code == 201, resp.text
    corpo = resp.json()
    assert corpo["quantidade"] == 2
    assert corpo["total_pago"] == 190.0
    assert corpo["total_desembolso"] == 195.0
    assert len(db_fake._dados["contas_pagar_baixas"]) == 2
    assert len(db_fake._dados["comprovantes"]) == 2

    repetido = client.post("/api/contas-pagar/baixas/lote", json=payload)
    assert repetido.status_code == 200
    assert [i["id"] for i in repetido.json()["itens"]] == [i["id"] for i in corpo["itens"]]
    assert len(db_fake._dados["contas_pagar_baixas"]) == 2

    invalido = {
        **payload,
        "idempotency_key": "lote-2",
        "itens": [
            {"parcela_id": parcelas[2]["id"], "valor_pago": 50.0, "juros": 0, "multa": 0, "desconto": 0},
            {"parcela_id": parcelas[2]["id"], "valor_pago": 50.0, "juros": 0, "multa": 0, "desconto": 0},
        ],
    }
    assert client.post("/api/contas-pagar/baixas/lote", json=invalido).status_code == 400
    assert len(db_fake._dados["contas_pagar_baixas"]) == 2


def test_cancelamento_bloqueado_com_baixa_e_exige_motivo(contas_pagar_client, db_fake):
    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client, cnpj="33.444.555/0001-66")
    hoje = _hoje()
    titulo = _criar_titulo(
        client,
        fornecedor["id"],
        valor_total=100.0,
        vencimentos=[(hoje + timedelta(days=1)).isoformat()],
        valores=[100.0],
    )
    baixa = client.post(
        f"/api/contas-pagar/{titulo['id']}/baixas",
        json={
            "parcela_id": titulo["parcelas"][0]["id"],
            "data_pagamento": hoje.isoformat(),
            "valor_pago": 20.0,
            "idempotency_key": "cancel-baixa",
        },
    )
    assert baixa.status_code == 201, baixa.text
    bloqueado = client.request(
        "DELETE", f"/api/contas-pagar/{titulo['id']}", json={"motivo": "não preciso mais"}
    )
    assert bloqueado.status_code == 409

    titulo2 = _criar_titulo(
        client,
        fornecedor["id"],
        tipo="Boleto",
        numero_nf=None,
        valor_total=50.0,
        vencimentos=[(hoje + timedelta(days=3)).isoformat()],
        valores=[50.0],
    )
    sem_motivo = client.request("DELETE", f"/api/contas-pagar/{titulo2['id']}", json={"motivo": " "})
    assert sem_motivo.status_code == 400
    cancelado = client.request(
        "DELETE", f"/api/contas-pagar/{titulo2['id']}", json={"motivo": "Lançamento duplicado"}
    )
    assert cancelado.status_code == 200, cancelado.text
    detalhe = client.get(f"/api/contas-pagar/{titulo2['id']}").json()
    assert detalhe["status"] == "Cancelado"
    assert detalhe["motivo_cancelamento"] == "Lançamento duplicado"
    assert detalhe["cancelado_por"] == "contas.pagar@munaretto.com"
    assert detalhe["cancelado_em"]

    edicao = client.put(f"/api/contas-pagar/{titulo2['id']}", json={"descricao": "tentativa"})
    assert edicao.status_code == 409
    historico = client.get(f"/api/contas-pagar/{titulo2['id']}/historico").json()
    assert any(h["acao"] == "cancelamento" for h in historico)


def test_comprovante_gerado_bloqueia_edicao_e_exclusao_manual(contas_pagar_client, db_fake):
    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client, cnpj="66.777.888/0001-99")
    hoje = _hoje()
    titulo = _criar_titulo(
        client,
        fornecedor["id"],
        valor_total=100.0,
        vencimentos=[(hoje + timedelta(days=2)).isoformat()],
        valores=[100.0],
    )
    baixa = client.post(
        f"/api/contas-pagar/{titulo['id']}/baixas",
        json={
            "parcela_id": titulo["parcelas"][0]["id"],
            "data_pagamento": hoje.isoformat(),
            "valor_pago": 100.0,
            "forma_pagamento": "pix",
            "idempotency_key": "comp-vinculado",
        },
    )
    assert baixa.status_code == 201, baixa.text
    comprovante_id = baixa.json()["comprovante_id"]

    salt = "0123456789abcdef"
    senha = "senhaAmbos123"
    valor_hash = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(salt), 100000).hex()
    db_fake._dados["usuarios"].append(
        {
            "id": 150,
            "nome": "Contabilidade e Contas",
            "email": "ambos.contas@munaretto.com",
            "senha": f"{salt}${valor_hash}",
            "permissoes": ["comprovantes", "contas_pagar"],
            "ativo": True,
            "precisa_trocar_senha": False,
        }
    )
    ambos = TestClient(app)
    login = ambos.post(
        "/api/usuarios/login",
        json={"email": "ambos.contas@munaretto.com", "senha": senha},
    )
    assert login.status_code == 200, login.text
    ambos.headers.update({"Authorization": f"Bearer {login.json()['token']}"})

    comprovante = ambos.get(f"/api/comprovantes/{comprovante_id}")
    assert comprovante.status_code == 200, comprovante.text
    assert comprovante.json()["conta_pagar_id"] == titulo["id"]
    assert comprovante.json()["conta_pagar_baixa_id"] == baixa.json()["id"]

    payload_edicao = {
        "tipo_documento": "Diversas",
        "descricao": "Tentativa manual",
        "data_pagamento": hoje.isoformat(),
        "valor_pago": 1.0,
    }
    assert ambos.put(f"/api/comprovantes/{comprovante_id}", json=payload_edicao).status_code == 409
    assert ambos.delete(f"/api/comprovantes/{comprovante_id}").status_code == 409

    assert client.delete(f"/api/contas-pagar/baixas/{baixa.json()['id']}").status_code == 200
    assert ambos.get(f"/api/comprovantes/{comprovante_id}").status_code == 404


def test_recorrencias_geram_titulos_idempotente(contas_pagar_client, db_fake):
    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client, cnpj="44.555.666/0001-77")
    template = client.post(
        "/api/contas-pagar/recorrencias/",
        json={
            "fornecedor_id": fornecedor["id"],
            "tipo_documento": "Aluguel",
            "descricao": "Aluguel do galpão",
            "categoria": "PROJETOS",
            "valor": 1500.0,
            "dia_vencimento": 31,
        },
    )
    assert template.status_code == 201, template.text
    pendentes = client.get("/api/contas-pagar/recorrencias/pendentes", params={"mes": "2026-02"})
    assert pendentes.status_code == 200
    assert len(pendentes.json()) == 1

    gerado = client.post("/api/contas-pagar/recorrencias/gerar", params={"mes": "2026-02"})
    assert gerado.status_code == 200, gerado.text
    assert gerado.json()["criados"] == 1
    assert gerado.json()["ignorados"] == 0
    titulos = db_fake._dados["contas_pagar"]
    assert len(titulos) == 1
    assert titulos[0]["mes_referencia"] == "2026-02"
    assert titulos[0]["data_vencimento"] == "2026-02-28"
    assert db_fake._dados["contas_pagar_parcelas"][0]["valor"] == 1500.0

    repetido = client.post("/api/contas-pagar/recorrencias/gerar", params={"mes": "2026-02"})
    assert repetido.json()["criados"] == 0
    assert repetido.json()["ignorados"] == 1
    assert len(db_fake._dados["contas_pagar"]) == 1
    pendentes = client.get("/api/contas-pagar/recorrencias/pendentes", params={"mes": "2026-02"})
    assert pendentes.json() == []


def test_importacao_xlsx_simulacao_duplicidade_e_criacao(contas_pagar_client, db_fake):
    client = contas_pagar_client
    hoje = _hoje()
    wb = Workbook()
    ws = wb.active
    ws.append(
        [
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
    )
    venc = hoje + timedelta(days=10)
    row = [
        "Fornecedor Importado",
        "55.666.777/0001-88",
        "Nota Fiscal",
        "9001",
        hoje.strftime("%d/%m/%Y"),
        "Material importado",
        "MATERIAL OBRAS",
        "100,00",
        "0,00",
        venc.strftime("%d/%m/%Y"),
        3,
    ]
    ws.append(row)
    ws.append(row)
    ws.append(["Fornecedor Erro", "", "Tipo Invalido", "", "", "", "", "0,00", "", "", 1])
    buffer = io.BytesIO()
    wb.save(buffer)
    conteudo = buffer.getvalue()

    simulado = client.post(
        "/api/contas-pagar/importar",
        data={"simular": "true", "ignorar_duplicados": "true"},
        files={
            "file": (
                "contas.xlsx",
                conteudo,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert simulado.status_code == 200, simulado.text
    corpo = simulado.json()
    assert corpo["simular"] is True
    assert corpo["total"] == 3
    assert corpo["importados"] == 1
    assert corpo["ignorados_duplicados"] == 1
    assert len(corpo["duplicados"]) == 1
    assert len(corpo["erros"]) == 1
    assert db_fake._dados["contas_pagar"] == []

    importado = client.post(
        "/api/contas-pagar/importar",
        data={"simular": "false", "ignorar_duplicados": "true"},
        files={
            "file": (
                "contas.xlsx",
                conteudo,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert importado.status_code == 200, importado.text
    assert importado.json()["importados"] == 1
    assert len(db_fake._dados["fornecedores"]) == 1
    assert len(db_fake._dados["contas_pagar"]) == 1
    parcelas = db_fake._dados["contas_pagar_parcelas"]
    assert len(parcelas) == 3
    assert [p["valor"] for p in parcelas] == [33.33, 33.33, 33.34]
    assert db_fake._dados["contas_pagar"][0]["codigo"].startswith(f"CP-{hoje.year}-")

    segunda = client.post(
        "/api/contas-pagar/importar",
        data={"simular": "true", "ignorar_duplicados": "true"},
        files={
            "file": (
                "contas.xlsx",
                conteudo,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert segunda.json()["importados"] == 0
    assert segunda.json()["ignorados_duplicados"] == 2


def _criar_titulo_sem_tipo(client, fornecedor_id, *, numero_nf="1234", valor_total=100.0, data_emissao=None):
    hoje = _hoje()
    payload = {
        "fornecedor_id": fornecedor_id,
        "numero_nf": numero_nf,
        "data_emissao": data_emissao or hoje.isoformat(),
        "descricao": "Título sem tipo",
        "valor_total": valor_total,
        "desconto": 0,
        "parcelas": [
            {
                "numero": 1,
                "data_vencimento": (hoje + timedelta(days=10)).isoformat(),
                "valor": valor_total,
            }
        ],
    }
    resp = client.post("/api/contas-pagar/", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_titulo_sem_tipo_e_tipo_documento_definido_na_baixa(contas_pagar_client, db_fake):
    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client, cnpj="77.888.999/0001-11")
    hoje = _hoje()
    titulo = _criar_titulo_sem_tipo(client, fornecedor["id"], numero_nf="NF-900", valor_total=100.0)
    assert titulo.get("tipo_documento") is None

    parcela_id = titulo["parcelas"][0]["id"]
    criar = client.post(
        f"/api/contas-pagar/{titulo['id']}/baixas",
        json={
            "parcela_id": parcela_id,
            "data_pagamento": hoje.isoformat(),
            "valor_pago": 100.0,
            "forma_pagamento": "pix",
            "tipo_documento": "Boleto",
            "idempotency_key": "tipo-baixa-1",
        },
    )
    assert criar.status_code == 201, criar.text
    baixa = criar.json()
    assert baixa["tipo_documento"] == "Boleto"
    comp = db_fake._dados["comprovantes"][0]
    assert comp["tipo_documento"] == "Boleto"
    assert comp["nome"] == "Fornecedor X"
    assert comp["numero_nf"] == "NF-900"
    assert comp["data_emissao"] is None
    assert comp["descricao"] == "Fornecedor X · parcela 1/1"

    # Editar a baixa para Nota Fiscal: comprovante vira Diversas com os dados da NF do título.
    editar = client.put(
        f"/api/contas-pagar/baixas/{baixa['id']}",
        json={
            "data_pagamento": hoje.isoformat(),
            "valor_pago": 100.0,
            "juros": 0.0,
            "multa": 0.0,
            "desconto": 0.0,
            "forma_pagamento": "pix",
            "tipo_documento": "Nota Fiscal",
            "observacao": "",
        },
    )
    assert editar.status_code == 200, editar.text
    assert editar.json()["tipo_documento"] == "Nota Fiscal"
    comp = db_fake._dados["comprovantes"][0]
    assert comp["tipo_documento"] == "Diversas"
    assert comp["numero_nf"] == "NF-900"
    assert comp["data_emissao"] == hoje.isoformat()
    assert comp["descricao"] == "Fornecedor X · parcela 1/1"

    # Editar novamente para Pix: comprovante vai para Pix, mantém o número e limpa a data de emissão.
    editar_pix = client.put(
        f"/api/contas-pagar/baixas/{baixa['id']}",
        json={
            "data_pagamento": hoje.isoformat(),
            "valor_pago": 100.0,
            "forma_pagamento": "pix",
            "tipo_documento": "Pix",
        },
    )
    assert editar_pix.status_code == 200, editar_pix.text
    comp = db_fake._dados["comprovantes"][0]
    assert comp["tipo_documento"] == "Pix"
    assert comp["numero_nf"] == "NF-900"
    assert comp["data_emissao"] is None
    assert comp["descricao"] == "Fornecedor X · parcela 1/1"

    invalido = client.put(
        f"/api/contas-pagar/baixas/{baixa['id']}",
        json={
            "data_pagamento": hoje.isoformat(),
            "valor_pago": 100.0,
            "forma_pagamento": "pix",
            "tipo_documento": "Inexistente",
        },
    )
    assert invalido.status_code == 400


def test_baixa_em_lote_usa_tipo_documento_unico_e_fallback_legado(contas_pagar_client, db_fake):
    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client, cnpj="88.999.111/0001-22")
    hoje = _hoje()
    titulo_resp = client.post(
        "/api/contas-pagar/",
        json={
            "fornecedor_id": fornecedor["id"],
            "descricao": "Título em duas parcelas",
            "valor_total": 200.0,
            "desconto": 0,
            "parcelas": [
                {
                    "numero": 1,
                    "data_vencimento": (hoje + timedelta(days=10)).isoformat(),
                    "valor": 100.0,
                },
                {
                    "numero": 2,
                    "data_vencimento": (hoje + timedelta(days=40)).isoformat(),
                    "valor": 100.0,
                },
            ],
        },
    )
    assert titulo_resp.status_code == 201, titulo_resp.text
    titulo = titulo_resp.json()
    parcela_ids = [p["id"] for p in titulo["parcelas"]]

    invalido = client.post(
        "/api/contas-pagar/baixas/lote",
        json={
            "idempotency_key": "lote-tipo-invalido",
            "data_pagamento": hoje.isoformat(),
            "forma_pagamento": "pix",
            "tipo_documento": "Inexistente",
            "itens": [{"parcela_id": parcela_ids[0], "valor_pago": 100.0}],
        },
    )
    assert invalido.status_code == 400

    resp = client.post(
        "/api/contas-pagar/baixas/lote",
        json={
            "idempotency_key": "lote-tipo-1",
            "data_pagamento": hoje.isoformat(),
            "forma_pagamento": "pix",
            "tipo_documento": "Pix",
            "itens": [
                {"parcela_id": parcela_ids[0], "valor_pago": 100.0},
                {"parcela_id": parcela_ids[1], "valor_pago": 100.0},
            ],
        },
    )
    assert resp.status_code == 201, resp.text
    itens = resp.json()["itens"]
    assert [item["tipo_documento"] for item in itens] == ["Pix", "Pix"]
    comprovantes = db_fake._dados["comprovantes"]
    assert len(comprovantes) == 2
    assert [comp["tipo_documento"] for comp in comprovantes] == ["Pix", "Pix"]
    # Sem número de documento no título, a descrição usa o código como referência.
    codigo = titulo["codigo"]
    assert comprovantes[0]["numero_nf"] is None
    assert comprovantes[0]["descricao"] == f"Fornecedor X · {codigo} · parcela 1/2"
    assert comprovantes[1]["descricao"] == f"Fornecedor X · {codigo} · parcela 2/2"

    # Compatibilidade: baixa sem tipo_documento herda o tipo do título (legado).
    titulo_legado = _criar_titulo(
        client,
        fornecedor["id"],
        tipo="Boleto",
        numero_nf=None,
        valor_total=50.0,
        vencimentos=[(hoje + timedelta(days=15)).isoformat()],
        valores=[50.0],
    )
    legado = client.post(
        f"/api/contas-pagar/{titulo_legado['id']}/baixas",
        json={
            "parcela_id": titulo_legado["parcelas"][0]["id"],
            "data_pagamento": hoje.isoformat(),
            "valor_pago": 50.0,
            "idempotency_key": "baixa-legado",
        },
    )
    assert legado.status_code == 201, legado.text
    assert legado.json()["tipo_documento"] == "Boleto"
    comprovante_legado = db_fake._dados["comprovantes"][2]
    assert comprovante_legado["tipo_documento"] == "Boleto"
    assert comprovante_legado["numero_nf"] is None
    assert comprovante_legado["descricao"].startswith("Fornecedor X · CP-")
    assert comprovante_legado["descricao"].endswith("· parcela 1/1")


def _payload_titulo(fornecedor_id, categoria):
    hoje = _hoje()
    return {
        "fornecedor_id": fornecedor_id,
        "categoria": categoria,
        "descricao": "Título com categoria",
        "valor_total": 100.0,
        "desconto": 0,
        "parcelas": [
            {
                "numero": 1,
                "data_vencimento": (hoje + timedelta(days=10)).isoformat(),
                "valor": 100.0,
            }
        ],
    }


def test_categorias_fixas_validacao_normalizacao_e_legado(contas_pagar_client, db_fake):
    from utils.documentos_financeiros import CATEGORIAS_CONTAS_PAGAR

    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client, cnpj="99.111.222/0001-33")

    lista = client.get("/api/contas-pagar/categorias")
    assert lista.status_code == 200
    assert lista.json() == CATEGORIAS_CONTAS_PAGAR
    assert lista.json()[0] == "COMBUSTIVEL"
    assert lista.json()[-1] == "OUTROS"

    # Normaliza caixa/acentos para o rótulo canônico.
    criado = client.post("/api/contas-pagar/", json=_payload_titulo(fornecedor["id"], "combustivel"))
    assert criado.status_code == 201, criado.text
    titulo = criado.json()
    assert titulo["categoria"] == "COMBUSTIVEL"

    # Categoria fora da lista é rejeitada no cadastro.
    invalido = client.post("/api/contas-pagar/", json=_payload_titulo(fornecedor["id"], "Material"))
    assert invalido.status_code == 400
    assert "Categoria inválida" in invalido.json()["detail"]

    # Categoria vazia continua permitida (opcional).
    sem_categoria = client.post("/api/contas-pagar/", json=_payload_titulo(fornecedor["id"], ""))
    assert sem_categoria.status_code == 201, sem_categoria.text
    assert sem_categoria.json()["categoria"] is None

    # Atualização com categoria válida normaliza.
    atualizado = client.put(f"/api/contas-pagar/{titulo['id']}", json={"categoria": "alimentacao"})
    assert atualizado.status_code == 200, atualizado.text
    assert atualizado.json()["categoria"] == "ALIMENTAÇÃO"

    # Atualização com categoria inválida é rejeitada.
    assert client.put(f"/api/contas-pagar/{titulo['id']}", json={"categoria": "Energia"}).status_code == 400

    # Categoria legada (fora da lista) é preservada se não for alterada.
    db_fake._dados["contas_pagar"][0]["categoria"] = "Material"
    mantido = client.put(f"/api/contas-pagar/{titulo['id']}", json={"categoria": "Material"})
    assert mantido.status_code == 200, mantido.text
    assert mantido.json()["categoria"] == "Material"
    trocado = client.put(f"/api/contas-pagar/{titulo['id']}", json={"categoria": "MATERIAL OBRAS"})
    assert trocado.status_code == 200, trocado.text
    assert trocado.json()["categoria"] == "MATERIAL OBRAS"

    # Recorrência: valida categoria fixa e preserva legado.
    rec_payload = {
        "fornecedor_id": fornecedor["id"],
        "tipo_documento": "Aluguel",
        "descricao": "Recorrência teste",
        "categoria": "Energia",
        "valor": 10.0,
        "dia_vencimento": 5,
    }
    assert client.post("/api/contas-pagar/recorrencias/", json=rec_payload).status_code == 400
    rec_payload["categoria"] = "detonacoes"
    rec = client.post("/api/contas-pagar/recorrencias/", json=rec_payload)
    assert rec.status_code == 201, rec.text
    assert rec.json()["categoria"] == "DETONAÇÕES"
    db_fake._dados["contas_pagar_recorrencias"][0]["categoria"] = "Estrutura"
    rec_payload["categoria"] = "Estrutura"
    rec_legado = client.put(f"/api/contas-pagar/recorrencias/{rec.json()['id']}", json=rec_payload)
    assert rec_legado.status_code == 200, rec_legado.text
    assert rec_legado.json()["categoria"] == "Estrutura"


def test_importacao_valida_categoria_fixa(contas_pagar_client, db_fake):
    client = contas_pagar_client
    hoje = _hoje()
    wb = Workbook()
    ws = wb.active
    ws.append(
        [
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
    )

    def linha(nome, categoria, numero_nf):
        return [
            nome,
            "",
            "Nota Fiscal",
            numero_nf,
            hoje.strftime("%d/%m/%Y"),
            "Importado",
            categoria,
            "100,00",
            "0,00",
            (hoje + timedelta(days=10)).strftime("%d/%m/%Y"),
            1,
        ]

    ws.append(linha("Fornecedor Cat Valida", "material construcao", "9001"))
    ws.append(linha("Fornecedor Cat Invalida", "Categoria X", "9002"))
    buffer = io.BytesIO()
    wb.save(buffer)
    resp = client.post(
        "/api/contas-pagar/importar",
        data={"simular": "false", "ignorar_duplicados": "true"},
        files={
            "file": (
                "contas.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert resp.status_code == 200, resp.text
    corpo = resp.json()
    assert corpo["importados"] == 1
    assert len(corpo["erros"]) == 1
    assert "Categoria inválida" in corpo["erros"][0]["mensagem"]
    assert db_fake._dados["contas_pagar"][0]["categoria"] == "MATERIAL CONSTRUÇÃO"
    assert db_fake._dados["contas_pagar"][0]["fornecedor_nome"] == "Fornecedor Cat Valida"


def test_cancelar_titulo_exclui_manutencoes_vinculadas_com_permissao(contas_pagar_manutencao_client):
    client = contas_pagar_manutencao_client
    fornecedor = _criar_fornecedor(client, nome="Oficina Mecânica", cnpj="98.765.432/0001-10")
    titulo = _criar_titulo(client, fornecedor["id"], categoria="MECANICA", valor_total=500.0, desconto=50.0)
    assert titulo["categoria"] == "MECANICA"

    resp = client.post("/api/manutencao/veiculos", json={"modelo": "VW Delivery", "placa": "MEC-1001"})
    assert resp.status_code == 201, resp.text
    veiculo_id = resp.json()["id"]

    resp = client.post(
        "/api/manutencao/manutencoes",
        json={
            "veiculo_id": veiculo_id,
            "tipo": "Manutenção",
            "descricao": "Troca de embreagem",
            "data_servico": _hoje().isoformat(),
            "oficina": "Oficina Mecânica",
            "valor": 450.0,
            "conta_pagar_id": titulo["id"],
        },
    )
    assert resp.status_code == 201, resp.text

    vinculadas = client.get("/api/manutencao/manutencoes", params={"conta_pagar_id": titulo["id"]})
    assert vinculadas.status_code == 200
    assert len(vinculadas.json()) == 1
    assert vinculadas.json()[0]["veiculo_placa"] == "MEC1001"

    resp = client.request(
        "DELETE",
        f"/api/contas-pagar/{titulo['id']}",
        json={"motivo": "Título lançado incorretamente", "excluir_manutencoes": True},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["manutencoes_excluidas"] == 1

    vinculadas = client.get("/api/manutencao/manutencoes", params={"conta_pagar_id": titulo["id"]})
    assert vinculadas.status_code == 200
    assert vinculadas.json() == []

    # O lançamento correto seguinte pode gerar nova manutenção sem duplicar a antiga.
    resp = client.post(
        "/api/manutencao/manutencoes",
        json={
            "veiculo_id": veiculo_id,
            "tipo": "Manutenção",
            "descricao": "Troca de embreagem (corrigido)",
            "data_servico": _hoje().isoformat(),
            "valor": 450.0,
        },
    )
    assert resp.status_code == 201, resp.text
    todas = client.get(f"/api/manutencao/veiculos/{veiculo_id}/manutencoes").json()
    assert len(todas) == 1


def test_cancelar_titulo_sem_permissao_nao_exclui_manutencao(contas_pagar_client, db_fake):
    client = contas_pagar_client
    fornecedor = _criar_fornecedor(client, nome="Borracharia", cnpj="11.222.333/0001-44")
    titulo = _criar_titulo(client, fornecedor["id"], categoria="BORRACHARIA", valor_total=300.0)
    db_fake._dados["manutencoes"].append(
        {
            "id": 1,
            "veiculo_id": 1,
            "tipo": "Troca de pneus",
            "data_servico": _hoje().isoformat(),
            "valor": 300.0,
            "conta_pagar_id": titulo["id"],
        }
    )

    resp = client.request(
        "DELETE",
        f"/api/contas-pagar/{titulo['id']}",
        json={"motivo": "Título errado", "excluir_manutencoes": True},
    )
    assert resp.status_code == 403
    assert db_fake._dados["contas_pagar"][0]["ativo"] is True
    assert len(db_fake._dados["manutencoes"]) == 1

    resp = client.request(
        "DELETE",
        f"/api/contas-pagar/{titulo['id']}",
        json={"motivo": "Título errado"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["manutencoes_excluidas"] == 0
    assert len(db_fake._dados["manutencoes"]) == 1
