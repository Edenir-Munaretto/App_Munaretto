from datetime import date

from tests.conftest import _criar_e_logar


def _dashboard_client(client, db_fake):
    return _criar_e_logar(
        client,
        db_fake,
        98,
        "Painel",
        "painel@munaretto.com",
        "senhaPainel123",
        ["dashboard"],
    )


def test_resumo_nao_retorna_alertas_de_ferias(client, db_fake, monkeypatch):
    monkeypatch.setattr("routers.dashboard._hoje", lambda: date(2026, 1, 15))
    db_fake._dados["gestao_ferias"] = [
        {
            "id": 1,
            "nome": "Maria",
            "data_inicio": "2026-01-10",
            "data_retorno": "2026-02-09",
            "data_limite": "2026-12-01",
            "status": "Agendado",
        }
    ]
    dash = _dashboard_client(client, db_fake)

    resp = dash.get("/api/dashboard/resumo")

    assert resp.status_code == 200, resp.text
    dados = resp.json()
    assert "alertas_ferias" not in dados
    assert dados["ferias"] == {"ativas": 1}
