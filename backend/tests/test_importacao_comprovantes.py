"""Testes da importação em lote de comprovantes/boletos via planilha .xlsx.

Cobre: download do modelo, importação com dados válidos e inválidos,
validação de formato e de tipos/valores.
"""

import hashlib
import io

import pytest
from openpyxl import Workbook, load_workbook

from routers.comprovantes import _calcular_outros_ibs_cbs


def _hash_senha(senha: str) -> str:
    salt = "0123456789abcdef"
    valor = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(salt), 100000).hex()
    return f"{salt}${valor}"


def _montar_planilha(linhas):
    """Monta uma planilha .xlsx com o cabeçalho do modelo e as linhas dadas."""
    cabecalhos = [
        "Tipo do Documento",
        "Nome",
        "CNPJ/CPF",
        "Número NF",
        "Data de Emissão",
        "Data de Vencimento",
        "Data de Pagamento",
        "Descrição",
        "Valor Total",
        "Base de Cálculo",
        "Valor INSS",
        "Valor ISS",
        "Valor Líquido",
        "Valor Pago",
        "Valor Juros",
        "Local de Serviço",
        "Forma de Pagamento",
    ]
    wb = Workbook()
    ws = wb.active
    for r, linha in enumerate([cabecalhos, *linhas], start=1):
        for c, valor in enumerate(linha, start=1):
            # ws.cell com valor None ainda materializa a linha (como o Excel faz)
            ws.cell(row=r, column=c, value=valor)
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


@pytest.fixture
def comprovante_client(client, db_fake):
    """Cliente autenticado com permissão de módulo 'comprovantes'."""
    db_fake._dados["usuarios"].append(
        {
            "id": 99,
            "nome": "Contabilidade",
            "email": "contabilidade@munaretto.com",
            "senha": _hash_senha("senhaCont1"),
            "permissoes": ["comprovantes"],
            "ativo": True,
            "precisa_trocar_senha": False,
        }
    )
    resp = client.post(
        "/api/usuarios/login",
        json={"email": "contabilidade@munaretto.com", "senha": "senhaCont1"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


def test_download_modelo(comprovante_client):
    resp = comprovante_client.get("/api/comprovantes/modelo")
    assert resp.status_code == 200
    assert resp.content[:2] == b"PK"  # assinatura de arquivo ZIP/xlsx
    assert "modelo_comprovantes.xlsx" in resp.headers.get("content-disposition", "")


def test_importar_planilha_valida(comprovante_client, db_fake):
    buffer = _montar_planilha(
        [
            [
                "Boleto",
                "Energia",
                "00.000.000/0001-00",
                None,
                None,
                "15/08/2026",
                "16/08/2026",
                "Conta de energia",
                None,
                None,
                None,
                None,
                None,
                "1500,00",
                "0,00",
                None,
                "boleto",
            ],
            [
                "Nota Fiscal",
                "Fornecedor Ltda",
                "12.345.678/0001-90",
                "12345",
                "10/08/2026",
                None,
                None,
                None,
                "5000,00",
                "5000,00",
                "550,00",
                "250,00",
                "4200,00",
                None,
                None,
                "São Paulo/SP",
                None,
            ],
        ]
    )
    resp = comprovante_client.post(
        "/api/comprovantes/importar",
        files={"file": ("planilha.xlsx", buffer, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["importados"] == 2
    assert data["erros"] == []
    assert data["total"] == 2

    comprovantes = db_fake._dados["comprovantes"]
    assert len(comprovantes) == 2
    assert comprovantes[0]["tipo_documento"] == "Boleto"
    assert comprovantes[0]["valor_pago"] == 1500.0
    assert comprovantes[0]["data_vencimento"] == "2026-08-15"
    assert comprovantes[0]["forma_pagamento"] == "boleto"
    assert comprovantes[1]["tipo_documento"] == "Nota Fiscal"
    assert comprovantes[1]["valor_liquido"] == 4200.0


def test_importar_linha_invalida_reporta_erro(comprovante_client, db_fake):
    buffer = _montar_planilha(
        [
            [
                "Boleto",
                "Energia",
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
            ],  # sem descrição/valor
            [
                "Tipo Errado",
                "X",
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                "100,00",
                None,
                None,
                None,
            ],
        ]
    )
    resp = comprovante_client.post(
        "/api/comprovantes/importar",
        files={"file": ("invalida.xlsx", buffer, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["importados"] == 0
    assert len(data["erros"]) == 2


def test_importar_arquivo_nao_xlsx(comprovante_client):
    resp = comprovante_client.post(
        "/api/comprovantes/importar",
        files={"file": ("arquivo.txt", io.BytesIO(b"dados"), "text/plain")},
    )
    assert resp.status_code == 400


def test_sem_permissao_nao_importa(client, db_fake):
    db_fake._dados["usuarios"].append(
        {
            "id": 98,
            "nome": "Sem Permissão",
            "email": "semperm@munaretto.com",
            "senha": _hash_senha("senhaSem1"),
            "permissoes": ["clientes"],
            "ativo": True,
            "precisa_trocar_senha": False,
        }
    )
    resp = client.post(
        "/api/usuarios/login",
        json={"email": "semperm@munaretto.com", "senha": "senhaSem1"},
    )
    token = resp.json()["token"]
    resp2 = client.get("/api/comprovantes/modelo", headers={"Authorization": f"Bearer {token}"})
    assert resp2.status_code == 403


def test_importar_simulacao_nao_grava(comprovante_client, db_fake):
    """Modo simulação valida e informa o que seria importado sem gravar nada."""
    buffer = _montar_planilha(
        [
            [
                "Boleto",
                "Energia",
                "00.000.000/0001-00",
                None,
                None,
                "15/08/2026",
                "16/08/2026",
                "Conta de energia",
                None,
                None,
                None,
                None,
                None,
                "1500,00",
                "0,00",
                None,
                "boleto",
            ],
        ]
    )
    resp = comprovante_client.post(
        "/api/comprovantes/importar",
        files={"file": ("planilha.xlsx", buffer, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"simular": "true"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["simular"] is True
    assert data["importados"] == 1
    assert data["erros"] == []
    # Nada deve ter sido gravado no banco fake
    assert "comprovantes" not in db_fake._dados or db_fake._dados["comprovantes"] == []


def test_importar_conta_linhas_vazias_ignoradas(comprovante_client, db_fake):
    """Linhas totalmente vazias são contadas como 'ignoradas' no relatório."""
    buffer = _montar_planilha(
        [
            [
                "Boleto",
                "Energia",
                "00.000.000/0001-00",
                None,
                None,
                "15/08/2026",
                "16/08/2026",
                "Conta de energia",
                None,
                None,
                None,
                None,
                None,
                "1500,00",
                "0,00",
                None,
                "boleto",
            ],
            ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", ""],
        ]
    )
    resp = comprovante_client.post(
        "/api/comprovantes/importar",
        files={"file": ("planilha.xlsx", buffer, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["importados"] == 1
    assert data["ignoradas"] == 2
    assert data["total"] == 1


def test_listagem_paginada_interna(comprovante_client, db_fake):
    """A listagem retorna todos os registros mesmo com mais de 1000 linhas."""
    db_fake._dados["comprovantes"] = [
        {
            "id": i,
            "tipo_documento": "Boleto",
            "nome": None,
            "descricao": f"Registro {i}",
            "data_registro": f"2026-08-14T00:00:0{i % 10}.000Z",
        }
        for i in range(1, 2005)
    ]
    resp = comprovante_client.get("/api/comprovantes/")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) == 2004


def test_listagem_ordena_por_data_pagamento(comprovante_client, db_fake):
    """Com ordenar_por=data_pagamento, o mais recente vem primeiro."""
    db_fake._dados["comprovantes"] = [
        {
            "id": 1,
            "tipo_documento": "Pix",
            "nome": None,
            "descricao": "Antigo",
            "data_pagamento": "2026-01-10",
            "data_registro": "2026-08-01T10:00:00Z",
        },
        {
            "id": 2,
            "tipo_documento": "Pix",
            "nome": None,
            "descricao": "Recente",
            "data_pagamento": "2026-08-14",
            "data_registro": "2026-08-01T11:00:00Z",
        },
    ]
    resp = comprovante_client.get("/api/comprovantes/?ordenar_por=data_pagamento")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data[0]["id"] == 2  # mais recente primeiro
    assert data[1]["id"] == 1


def test_listagem_ordena_por_data_emissao(comprovante_client, db_fake):
    """Com ordenar_por=data_emissao, notas fiscais mais recentes vêm primeiro."""
    db_fake._dados["comprovantes"] = [
        {
            "id": 1,
            "tipo_documento": "Nota Fiscal",
            "nome": None,
            "descricao": "Antiga",
            "data_emissao": "2026-01-10",
            "data_registro": "2026-08-01T10:00:00Z",
        },
        {
            "id": 2,
            "tipo_documento": "Nota Fiscal",
            "nome": None,
            "descricao": "Recente",
            "data_emissao": "2026-08-14",
            "data_registro": "2026-08-01T11:00:00Z",
        },
    ]
    resp = comprovante_client.get("/api/comprovantes/?ordenar_por=data_emissao")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data[0]["id"] == 2  # emissão mais recente primeiro
    assert data[1]["id"] == 1


def test_importar_folha_pagamento_e_aliases(comprovante_client, db_fake):
    """Folha Pag. é aceita na importação, inclusive com variações do nome."""
    buffer = _montar_planilha(
        [
            [
                "Folha Pag.",
                None,
                None,
                None,
                None,
                None,
                "05/08/2026",
                "Folha de agosto",
                None,
                None,
                None,
                None,
                None,
                "2500,00",
                "0,00",
                None,
                "boleto",
            ],
            [
                "Folha de Pagamento",
                None,
                None,
                None,
                None,
                None,
                "05/09/2026",
                "Folha de setembro",
                None,
                None,
                None,
                None,
                None,
                "2600,00",
                "0,00",
                None,
                "pix",
            ],
        ]
    )
    resp = comprovante_client.post(
        "/api/comprovantes/importar",
        files={"file": ("planilha.xlsx", buffer, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["importados"] == 2
    assert data["erros"] == []

    tipos = [registro["tipo_documento"] for registro in db_fake._dados["comprovantes"]]
    assert tipos == ["Folha Pag.", "Folha Pag."]


def test_filtrar_folha_pagamento(comprovante_client, db_fake):
    """O filtro por tipo devolve apenas os lançamentos de Folha Pag."""
    db_fake._dados["comprovantes"] = [
        {
            "id": 1,
            "tipo_documento": "Folha Pag.",
            "descricao": "Folha de agosto",
            "valor_pago": 2500.0,
            "data_pagamento": "2026-08-05",
            "data_registro": "2026-08-05T10:00:00Z",
        },
        {
            "id": 2,
            "tipo_documento": "Boleto",
            "descricao": "Conta de energia",
            "valor_pago": 1500.0,
            "data_pagamento": "2026-08-06",
            "data_registro": "2026-08-06T10:00:00Z",
        },
    ]

    resp = comprovante_client.get("/api/comprovantes/?tipo_documento=Folha%20Pag.")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert [registro["id"] for registro in data] == [1]
    assert data[0]["tipo_documento"] == "Folha Pag."


def test_calcular_outros_ibs_cbs():
    assert (
        _calcular_outros_ibs_cbs(
            {
                "valor_total": 5000.0,
                "valor_inss": 550.0,
                "valor_iss": 250.0,
                "valor_liquido": 4000.0,
            }
        )
        == 200.0
    )
    assert (
        _calcular_outros_ibs_cbs(
            {
                "valor_total": 1000.0,
                "valor_inss": 0.0,
                "valor_iss": 50.0,
                "valor_liquido": 1000.0,
            }
        )
        == 0.0
    )
    # Pessoa física (CPF): ISS destacado não é descontado.
    assert (
        _calcular_outros_ibs_cbs(
            {
                "cnpj": "123.456.789-00",
                "valor_total": 1000.0,
                "valor_inss": 0.0,
                "valor_iss": 50.0,
                "valor_liquido": 1000.0,
            }
        )
        == 0.0
    )
    # Pessoa física com desconto real além do ISS.
    assert (
        _calcular_outros_ibs_cbs(
            {
                "cnpj": "123.456.789-00",
                "valor_total": 1000.0,
                "valor_inss": 0.0,
                "valor_iss": 50.0,
                "valor_liquido": 900.0,
            }
        )
        == 100.0
    )


def test_exportar_nota_fiscal_pf_nao_desconta_iss(comprovante_client, db_fake):
    """A planilha exportada usa a mesma regra da tela: PF não desconta ISS."""
    db_fake._dados["comprovantes"] = [
        {
            "id": 1,
            "tipo_documento": "Nota Fiscal",
            "nome": "Pessoa Física",
            "cnpj": "123.456.789-00",
            "data_emissao": "2026-10-01",
            "data_registro": "2026-10-01T10:00:00Z",
            "valor_total": 1000.0,
            "valor_inss": 0.0,
            "valor_iss": 50.0,
            "valor_liquido": 1000.0,
        }
    ]

    resp = comprovante_client.get("/api/comprovantes/exportar?tipo_documento=Nota%20Fiscal")
    assert resp.status_code == 200, resp.text

    wb = load_workbook(io.BytesIO(resp.content))
    ws = wb.active
    cabecalhos = [celula.value for celula in ws[1]]
    coluna = cabecalhos.index("Outros/IBS/CBS") + 1
    assert ws.cell(row=2, column=coluna).value == 0
    assert ws.cell(row=2, column=coluna).number_format == "[$R$-pt-BR] #,##0.00"
    coluna_total = cabecalhos.index("Valor Total") + 1
    assert ws.cell(row=2, column=coluna_total).number_format == "[$R$-pt-BR] #,##0.00"


def test_importar_nota_fiscal_preserva_liquido_informado(comprovante_client, db_fake):
    """O líquido da nota é mantido mesmo quando há outros descontos."""
    buffer = _montar_planilha(
        [
            [
                "Nota Fiscal",
                "Fornecedor Ltda",
                "12.345.678/0001-90",
                "12345",
                "10/08/2026",
                None,
                None,
                None,
                "5000,00",
                "5000,00",
                "550,00",
                "250,00",
                "4000,00",
                None,
                None,
                "São Paulo/SP",
                None,
            ],
        ]
    )
    resp = comprovante_client.post(
        "/api/comprovantes/importar",
        files={"file": ("planilha.xlsx", buffer, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["importados"] == 1
    registro = db_fake._dados["comprovantes"][0]
    assert registro["valor_liquido"] == 4000.0


def test_filtrar_nota_fiscal_usa_somente_data_emissao(comprovante_client, db_fake):
    """Nota Fiscal filtra pela emissão; pagamento fora do período é ignorado."""
    db_fake._dados["comprovantes"] = [
        {
            "id": 1,
            "tipo_documento": "Nota Fiscal",
            "nome": "Dentro do período",
            "data_emissao": "2026-08-10",
            "data_pagamento": "2026-09-10",
            "data_registro": "2026-08-10T10:00:00Z",
            "valor_total": 100.0,
            "valor_liquido": 100.0,
        },
        {
            "id": 2,
            "tipo_documento": "Nota Fiscal",
            "nome": "Fora do período",
            "data_emissao": "2026-07-10",
            "data_pagamento": "2026-08-15",
            "data_registro": "2026-07-10T10:00:00Z",
            "valor_total": 200.0,
            "valor_liquido": 200.0,
        },
    ]

    resp = comprovante_client.get(
        "/api/comprovantes/?tipo_documento=Nota%20Fiscal&data_inicio=2026-08-01&data_fim=2026-08-31"
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert [registro["id"] for registro in data] == [1]
