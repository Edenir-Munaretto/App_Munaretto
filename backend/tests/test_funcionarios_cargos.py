"""Testes da listagem de cargos usada no cadastro de funcionários.

O cargo faz parte do cadastro do funcionário, então usuários com o módulo
Funcionários devem conseguir carregar as opções sem depender do módulo SST.
"""

import hashlib


def _hash_senha(senha: str) -> str:
    salt = "0123456789abcdef"
    valor = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(salt), 100000).hex()
    return f"{salt}${valor}"


def _logar(client, db_fake, uid, email, senha, permissoes):
    db_fake._dados["usuarios"].append(
        {
            "id": uid,
            "nome": f"Usuário {uid}",
            "email": email,
            "senha": _hash_senha(senha),
            "permissoes": permissoes,
            "ativo": True,
            "precisa_trocar_senha": False,
        }
    )
    resp = client.post("/api/usuarios/login", json={"email": email, "senha": senha})
    assert resp.status_code == 200, resp.text
    client.headers.update({"Authorization": f"Bearer {resp.json()['token']}"})


def _semear_cargos(db_fake):
    db_fake._dados["cargos"] = [
        {"id": 3, "nome": "Servente", "ativo": True},
        {"id": 1, "nome": "Eletricista", "ativo": True},
        {"id": 2, "nome": "Cargo Inativo", "ativo": False},
    ]


def test_usuario_do_modulo_funcionarios_lista_cargos_ativos(client, db_fake):
    _semear_cargos(db_fake)
    _logar(client, db_fake, 700, "rh@munaretto.com", "senhaRh123", ["funcionarios"])

    resp = client.get("/api/funcionarios/cargos")

    assert resp.status_code == 200, resp.text
    assert resp.json() == [
        {"id": 1, "nome": "Eletricista"},
        {"id": 3, "nome": "Servente"},
    ]


def test_usuario_de_configuracoes_tambem_lista_cargos(client, db_fake):
    _semear_cargos(db_fake)
    _logar(client, db_fake, 701, "config@munaretto.com", "senhaAdmin123", ["configuracoes"])

    resp = client.get("/api/funcionarios/cargos")

    assert resp.status_code == 200, resp.text
    assert len(resp.json()) == 2


def test_usuario_sem_permissao_nao_lista_cargos(client, db_fake):
    _logar(client, db_fake, 702, "fluxo@munaretto.com", "senhaFluxo123", ["fluxo"])

    resp = client.get("/api/funcionarios/cargos")

    assert resp.status_code == 403
