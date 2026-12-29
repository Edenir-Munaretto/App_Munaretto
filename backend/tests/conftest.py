import hashlib
import os
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from main import app
from supabase_client import get_supabase
from tests.supabase_fake import SupabaseFake


def _hash_senha(senha: str) -> str:
    salt = "0123456789abcdef"
    valor = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(salt), 100000).hex()
    return f"{salt}${valor}"


@pytest.fixture(autouse=True)
def _limpar_caches_globais():
    """Zera caches em memória entre testes (auth, notificações, dashboard, SST)."""
    from auth import limpar_cache_usuarios
    from routers.dashboard import limpar_cache_dashboard
    from routers.notificacoes import resetar_geracao_lembretes
    from routers.sst import limpar_cache_alertas_sst

    def _limpar():
        limpar_cache_usuarios()
        limpar_cache_dashboard()
        resetar_geracao_lembretes()
        limpar_cache_alertas_sst()

    _limpar()
    yield
    _limpar()


def _montar_dados_banco():
    return {
        "usuarios": [
            {
                "id": 1,
                "nome": "Administrador",
                "email": "admin@munaretto.com",
                "senha": "f3a1f7c47d63d1b8d3f5e67b7f9d2b3e$abcd" * 4,
                "permissoes": [
                    "dashboard",
                    "clientes",
                    "ferias",
                    "fluxo",
                    "documentos",
                    "comprovantes",
                    "recebimentos",
                    "configuracoes",
                ],
                "ativo": True,
                "precisa_trocar_senha": False,
            }
        ],
        "clientes": [
            {
                "id": 1,
                "nome": "Cliente Teste",
                "cpf_cnpj": "12345678901",
                "endereco": "Rua A, 100",
                "ativo": True,
                "data_cadastro": "2026-01-01T00:00:00Z",
            }
        ],
        "notificacoes": [],
        "funcionarios": [],
        "cargos": [],
        "treinamentos": [],
        "matriz_treinamentos": [],
        "funcionario_treinamentos": [],
        "aso": [],
        "epis": [],
        "funcionario_epis": [],
        "certificados": [],
        "veiculos": [],
        "manutencoes": [],
        "veiculo_equipamentos": [],
        "equipamento_reposicoes": [],
        "veiculo_documentos": [],
        "login_tentativas": [],
        # Módulo Controle de O.S
        "obras": [],
        "equipes": [],
        "equipe_membros": [],
        "produtos": [],
        "ordens_servico": [],
        "os_materiais": [],
        "os_apontamentos": [],
        "os_historico": [],
        "os_fotos": [],
        "os_checklist_modelos": [],
        "os_checklist_itens": [],
        "os_checklist_respostas": [],
        "sync_ops": [],
        # Agenda de Desligamentos Celesc
        "os_desligamentos": [],
        "os_desligamento_equipes": [],
        # Documentos Diversos do módulo SST
        "sst_documentos": [],
        # Módulo Devoluções Celesc
        "devolucoes_celesc": [],
        # Módulo Materiais por Cliente (isolado)
        "materiais": [],
        # Módulo Inspeções
        "inspecao_atividades": [],
        "inspecao_modelos": [],
        "inspecao_modelo_grupos": [],
        "inspecao_modelo_itens": [],
        "inspecoes": [],
        "inspecao_itens": [],
        "inspecao_respostas": [],
        "inspecao_fotos": [],
        "inspecao_assinantes": [],
        "inspecao_sync_ops": [],
        # Módulo Contas a Pagar
        "fornecedores": [],
        "contas_pagar": [],
        "contas_pagar_parcelas": [],
        "contas_pagar_baixas": [],
        "contas_pagar_recorrencias": [],
        "contas_pagar_historico": [],
    }


@pytest.fixture
def db_fake():
    return SupabaseFake(_montar_dados_banco())


@pytest.fixture
def client(monkeypatch, db_fake):
    monkeypatch.setenv("JWT_SECRET", "chave-de-teste-segura-12345678901234567890")
    monkeypatch.setenv("SUPABASE_URL", "http://teste")
    monkeypatch.setenv("SUPABASE_KEY", "chave")

    def _get_supabase():
        return db_fake

    app.dependency_overrides[get_supabase] = _get_supabase
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def sst_client(client, db_fake):
    """Cliente autenticado com permissão de módulo 'sst'."""
    db_fake._dados["usuarios"].append(
        {
            "id": 77,
            "nome": "Tecnico SST",
            "email": "sst@munaretto.com",
            "senha": _hash_senha("senhaSST123"),
            "permissoes": ["sst"],
            "ativo": True,
            "precisa_trocar_senha": False,
        }
    )
    resp = client.post(
        "/api/usuarios/login",
        json={"email": "sst@munaretto.com", "senha": "senhaSST123"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


@pytest.fixture
def manutencao_client(client, db_fake):
    """Cliente autenticado com permissão de módulo 'manutencao'."""
    db_fake._dados["usuarios"].append(
        {
            "id": 88,
            "nome": "Frota",
            "email": "frota@munaretto.com",
            "senha": _hash_senha("senhaFrota123"),
            "permissoes": ["manutencao"],
            "ativo": True,
            "precisa_trocar_senha": False,
        }
    )
    resp = client.post(
        "/api/usuarios/login",
        json={"email": "frota@munaretto.com", "senha": "senhaFrota123"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


def _criar_e_logar(client, db_fake, uid, nome, email, senha, permissoes, funcionario_id=None):
    """Helper dos fixtures do módulo O.S: cria usuário e retorna client logado.

    Cada chamada usa um TestClient próprio (evita que um fixture sobrescreva
    o token do outro quando um teste usa mais de um client).
    """
    db_fake._dados["usuarios"].append(
        {
            "id": uid,
            "nome": nome,
            "email": email,
            "senha": _hash_senha(senha),
            "permissoes": permissoes,
            "ativo": True,
            "precisa_trocar_senha": False,
            "funcionario_id": funcionario_id,
        }
    )
    novo = TestClient(app)
    resp = novo.post("/api/usuarios/login", json={"email": email, "senha": senha})
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    novo.headers.update({"Authorization": f"Bearer {token}"})
    return novo


@pytest.fixture
def clientes_client(client, db_fake):
    """Usuário com permissão apenas do módulo 'clientes'."""
    return _criar_e_logar(
        client,
        db_fake,
        90,
        "Cadastro Clientes",
        "clientes@munaretto.com",
        "senhaClientes123",
        ["clientes"],
    )


@pytest.fixture
def os_gestor_client(client, db_fake):
    """Gestor: permissão 'os' + 'dashboard' (visão completa do módulo)."""
    return _criar_e_logar(
        client,
        db_fake,
        91,
        "Gestor OS",
        "gestor.os@munaretto.com",
        "senhaGestor123",
        ["os", "dashboard"],
    )


@pytest.fixture
def os_campo_client(client, db_fake):
    """Usuário de campo: permissão 'os_campo' (restrito às equipes em que atua).

    Vinculado ao funcionário de id 10 (criado pelo _seed_cenario de test_os).
    """
    return _criar_e_logar(
        client,
        db_fake,
        92,
        "Lider Campo",
        "campo@munaretto.com",
        "senhaCampo123",
        ["os_campo"],
        funcionario_id=10,
    )


@pytest.fixture
def devolucoes_client(client, db_fake):
    """Usuário com permissão apenas do módulo 'devolucoes_celesc'."""
    return _criar_e_logar(
        client,
        db_fake,
        93,
        "Controle Devoluções",
        "devolucoes@munaretto.com",
        "senhaDevolucoes123",
        ["devolucoes_celesc"],
    )


@pytest.fixture
def materiais_client(client, db_fake):
    """Usuário com permissão apenas do módulo 'materiais'."""
    return _criar_e_logar(
        client,
        db_fake,
        94,
        "Controle Materiais",
        "materiais@munaretto.com",
        "senhaMateriais123",
        ["materiais"],
    )


@pytest.fixture
def inspecoes_gestor_client(client, db_fake):
    """Gestor do módulo Inspeções (cadastros + todas as inspeções)."""
    return _criar_e_logar(
        client,
        db_fake,
        95,
        "Gestor Inspeções",
        "gestor.inspecoes@munaretto.com",
        "senhaInspecoes123",
        ["inspecoes"],
    )


@pytest.fixture
def inspecoes_campo_client(client, db_fake):
    """Técnico de segurança (apenas inspeções próprias)."""
    return _criar_e_logar(
        client,
        db_fake,
        96,
        "Técnico Campo",
        "campo.inspecoes@munaretto.com",
        "senhaCampoInspecoes123",
        ["inspecoes_campo"],
    )


@pytest.fixture
def inspecoes_ambos_client(client, db_fake):
    """Técnico que também possui o perfil gestor (alterna Campo/Gestor)."""
    return _criar_e_logar(
        client,
        db_fake,
        97,
        "Técnico Gestor",
        "ambos.inspecoes@munaretto.com",
        "senhaAmbosInspecoes123",
        ["inspecoes", "inspecoes_campo"],
    )


@pytest.fixture
def contas_pagar_client(client, db_fake):
    """Usuário com permissão apenas do módulo 'contas_pagar'."""
    return _criar_e_logar(
        client,
        db_fake,
        98,
        "Financeiro Contas a Pagar",
        "contas.pagar@munaretto.com",
        "senhaContasPagar123",
        ["contas_pagar"],
    )


@pytest.fixture
def contas_pagar_manutencao_client(client, db_fake):
    """Usuário com permissões de Contas a Pagar e Manutenção."""
    return _criar_e_logar(
        client,
        db_fake,
        99,
        "Financeiro Frota",
        "contas.frota@munaretto.com",
        "senhaContasFrota123",
        ["contas_pagar", "manutencao"],
    )
