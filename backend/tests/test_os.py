"""Testes do módulo Controle de Ordens de Serviço (O.S).

Cobre as regras críticas:
- Geração de código único e status inicial 'rascunho';
- Máquina de estados (transições inválidas são rejeitadas);
- Trava do status 'Cancelada' (justificativa >= 5 caracteres; foto opcional);
- Apontamento H.H. (play promove a O.S, pause calcula minutos);
- Custo Real de Mão de Obra (zerado até definir valor por equipe);
- Permissão granular (usuário de campo só acessa O.S da própria equipe);
- Impressão do modelo oficial (CONSTRUÇÃO/LINHA VIVA).
"""

import os

from routers.os import TRANSICOES_STATUS

# ---------------------------------------------------------------------------
# Helpers de cenário
# ---------------------------------------------------------------------------


def _seed_cenario(db_fake):
    """Cria cliente, obra, produto e duas equipes com o líder de campo."""
    db = db_fake._dados
    db["funcionarios"].append(
        {
            "id": 10,
            "nome": "Líder de Campo",
            "cpf": "11111111111",
            "ativo": True,
        }
    )
    db["obras"].append(
        {
            "id": 5,
            "cliente_id": 1,
            "nome": "Obra Central",
            "ativo": True,
            "created_at": "2026-01-01T00:00:00Z",
        }
    )
    db["produtos"].append(
        {
            "id": 7,
            "codigo": "CIM-50",
            "nome": "Cimento CP-II 50kg",
            "unidade": "saco",
            "preco_unitario": 40.0,
            "ativo": True,
        }
    )
    db["equipes"].append({"id": 100, "nome": "Equipe A", "ativa": True})
    db["equipes"].append({"id": 200, "nome": "Equipe B", "ativa": True})
    db["equipe_membros"].append(
        {
            "id": 1,
            "equipe_id": 100,
            "funcionario_id": 10,
            "lider": True,
        }
    )


def _criar_os(client, **overrides):
    payload = {
        "obra_id": 5,
        "equipe_id": 100,
        "prioridade": "alta",
        "prazo_entrega": "2026-12-31",
        "descricao_escopo": "Reforma do pavimento térreo.",
        "custo_mo_orcado": 5000,
        **overrides,
    }
    return client.post("/api/os/", json=payload)


def _criar_os_aberta_em_andamento(client):
    """Cria a O.S e a move até 'em_andamento' (caminho válido)."""
    resp = _criar_os(client)
    assert resp.status_code == 201, resp.text
    os_id = resp.json()["id"]
    assert client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
    assert client.put(f"/api/os/{os_id}/status", json={"novo_status": "em_andamento"}).status_code == 200
    return os_id


def _anexar_foto_via_banco(db_fake, os_id, qtd=1):
    """Fotos anexadas direto no banco (o upload real usa B2/S3)."""
    fotos = []
    for i in range(qtd):
        registro = {
            "id": 900 + i,
            "os_id": os_id,
            "nome_original": f"evidencia{i}.jpg",
            "tamanho_bytes": 1000,
            "mime_type": "image/jpeg",
            "bucket_key": f"os_fotos/{os_id}/fake{i}.jpg",
        }
        db_fake._dados["os_fotos"].append(registro)
        fotos.append(registro["id"])
    return fotos


# ---------------------------------------------------------------------------
# Testes
# ---------------------------------------------------------------------------


class TestMaquinaEstados:
    def test_transicoes_validas_cobrem_todos_os_status(self):
        for origem in ("rascunho", "aberta", "em_andamento", "concluida", "cancelada"):
            assert origem in TRANSICOES_STATUS

    def test_criar_os_gera_codigo_e_rascunho(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = _criar_os(os_gestor_client)
        assert resp.status_code == 201, resp.text
        dados = resp.json()
        assert dados["codigo"] == "OS-2026-0001"
        assert dados["status"] == "rascunho"

        # Código sequencial na segunda criação
        resp2 = _criar_os(os_gestor_client)
        assert resp2.json()["codigo"] == "OS-2026-0002"

    def test_transicao_invalida_rascunho_para_concluida(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        resp = os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "concluida"})
        assert resp.status_code == 422
        assert "Transição inválida" in resp.json()["detail"]

    def test_caminho_completo_valido_e_historico_gravado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os_aberta_em_andamento(os_gestor_client)

        resp = os_gestor_client.put(
            f"/api/os/{os_id}/status",
            json={"novo_status": "concluida"},
        )
        assert resp.status_code == 200
        assert resp.json()["data_fim"] is not None

        hist = db_fake._dados["os_historico"]
        transicoes = [(h["status_anterior"], h["status_novo"]) for h in hist if h["os_id"] == os_id]
        assert (None, "rascunho") in transicoes
        assert ("rascunho", "aberta") in transicoes
        assert ("aberta", "em_andamento") in transicoes
        assert ("em_andamento", "concluida") in transicoes


class TestEquipeObrigatoria:
    """Sem equipe a O.S não é criada, não vai ao campo nem fica sem equipe."""

    def test_criar_sem_equipe_rejeitado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = os_gestor_client.post("/api/os/", json={"obra_id": 5, "prioridade": "alta"})
        assert resp.status_code == 422

    def test_criar_com_equipe_nula_rejeitado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = _criar_os(os_gestor_client, equipe_id=None)
        assert resp.status_code == 422

    def test_criar_com_equipe_inexistente_rejeitado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = _criar_os(os_gestor_client, equipe_id=999)
        assert resp.status_code == 404

    def test_editar_nao_permite_remover_equipe(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        resp = os_gestor_client.put(f"/api/os/{os_id}", json={"equipe_id": None})
        assert resp.status_code == 400
        assert "equipe" in resp.json()["detail"].lower()

    def test_editar_sem_enviar_equipe_preserva_a_atual(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        resp = os_gestor_client.put(f"/api/os/{os_id}", json={"prioridade": "baixa"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["equipe_id"] == 100

    def test_enviar_os_legada_sem_equipe_rejeitado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        db_fake._dados["ordens_servico"].append(
            {
                "id": 880,
                "codigo": "OS-2025-0880",
                "obra_id": 5,
                "equipe_id": None,
                "tipo": "construcao",
                "status": "rascunho",
                "prioridade": "media",
                "created_at": "2026-01-01T00:00:00Z",
            }
        )
        resp = os_gestor_client.put("/api/os/880/status", json={"novo_status": "aberta"})
        assert resp.status_code == 422
        assert "equipe" in resp.json()["detail"].lower()

        # Depois de vincular a equipe, o envio ao campo é liberado.
        assert os_gestor_client.put("/api/os/880", json={"equipe_id": 100}).status_code == 200
        assert os_gestor_client.put("/api/os/880/status", json={"novo_status": "aberta"}).status_code == 200


class TestTravaCancelada:
    """Cancelamento exige justificativa >= 5 caracteres (foto é opcional)."""

    def test_justificativa_curta_rejeita(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os_aberta_em_andamento(os_gestor_client)
        resp = os_gestor_client.put(
            f"/api/os/{os_id}/status",
            json={"novo_status": "cancelada", "justificativa": "ab"},
        )
        assert resp.status_code == 422
        assert "justificativa" in resp.json()["detail"].lower()

    def test_foto_de_outra_os_rejeita(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os_aberta_em_andamento(os_gestor_client)
        foto_alheia = _anexar_foto_via_banco(db_fake, os_id=os_id + 999)[0]
        resp = os_gestor_client.put(
            f"/api/os/{os_id}/status",
            json={
                "novo_status": "cancelada",
                "justificativa": "Cliente desistiu do serviço nesta obra.",
                "fotos_ids": [foto_alheia],
            },
        )
        assert resp.status_code == 422

    def test_cancelada_valida_grava_justificativa_no_historico(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os_aberta_em_andamento(os_gestor_client)
        resp = os_gestor_client.put(
            f"/api/os/{os_id}/status",
            json={
                "novo_status": "cancelada",
                "justificativa": "Cliente desistiu do serviço nesta obra.",
                "geolocalizacao": "-23.5505,-46.6333",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelada"
        evento = [h for h in db_fake._dados["os_historico"] if h["os_id"] == os_id and h["status_novo"] == "cancelada"]
        assert evento and evento[0]["justificativa"].startswith("Cliente desistiu")
        assert evento[0]["geolocalizacao_log"] == "-23.5505,-46.6333"

    def test_foto_opcional_da_propria_os_e_aceita(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os_aberta_em_andamento(os_gestor_client)
        fotos = _anexar_foto_via_banco(db_fake, os_id)
        resp = os_gestor_client.put(
            f"/api/os/{os_id}/status",
            json={
                "novo_status": "cancelada",
                "justificativa": "Cliente desistiu do serviço nesta obra.",
                "fotos_ids": fotos,
            },
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "cancelada"


class TestApontamentoHoras:
    """H.H.: play/pause e cálculo do Custo Real de Mão de Obra."""

    def test_play_promove_aberta_para_em_andamento(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        # O gestor cria a O.S; o campo executa o apontamento.
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        os_campo_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        resp = os_campo_client.post(f"/api/os/{os_id}/apontamentos", json={"acao": "play"})
        assert resp.status_code == 200, resp.text
        assert db_fake._dados["ordens_servico"][0]["status"] == "em_andamento"
        # Histórico registra a promoção automática
        eventos = [h for h in db_fake._dados["os_historico"] if h["status_novo"] == "em_andamento"]
        assert any("apontamento" in (h["justificativa"] or "") for h in eventos)

    def test_pause_duplo_rejeita(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        # O.S liberada para o campo (fora do rascunho, onde H.H. é proibido).
        assert os_campo_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        os_campo_client.post(f"/api/os/{os_id}/apontamentos", json={"acao": "play"})
        assert os_campo_client.post(f"/api/os/{os_id}/apontamentos", json={"acao": "play"}).status_code == 409
        assert os_campo_client.post(f"/api/os/{os_id}/apontamentos", json={"acao": "pause"}).status_code == 200
        assert os_campo_client.post(f"/api/os/{os_id}/apontamentos", json={"acao": "pause"}).status_code == 409

    def test_custo_mao_de_obra_no_resumo(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]

        # Bloco fechado de 120 min do líder; custo real fica zerado até que
        # o valor da hora seja definido por equipe.
        db_fake._dados["os_apontamentos"].append(
            {
                "id": 1,
                "os_id": os_id,
                "funcionario_id": 10,
                "inicio": "2026-03-01T08:00:00Z",
                "fim": "2026-03-01T10:00:00Z",
                "minutos_trabalhados": 120,
            }
        )

        resp = os_gestor_client.get(f"/api/os/{os_id}")
        assert resp.status_code == 200
        mo = resp.json()["mao_de_obra"]
        assert mo["total_horas"] == 2.0
        assert mo["custo_mo_real"] == 0.0
        assert mo["por_funcionario"][0]["nome"] == "Líder de Campo"


class TestMateriaisEPermissao:
    def test_lancamento_material_e_resumo(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        # USC normal: a quantidade gravada = peças x Qtd USC do cadastro (4 x 40).
        resp = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 7, "quantidade_usada": 4},
        )
        assert resp.status_code == 201

        resumo = os_gestor_client.get(f"/api/os/{os_id}").json()["materiais"]
        item = next(i for i in resumo["itens"] if i["produto_id"] == 7)
        assert item["aplicado"] == 160.0
        assert item["aplicado_normal"] == 160.0
        assert item["aplicado_especial"] == 0.0
        assert resumo["total_aplicado"] == 160.0

    def test_lancamento_usc_especial_converte(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        db_fake._dados["produtos"].append(
            {
                "id": 8,
                "codigo": "GRP-01",
                "nome": "Graparina Especial",
                "unidade": "pç",
                "preco_unitario": 0.48,
                "qtd_usc_especial": 0.67,
                "ativo": True,
            }
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        resp = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 8, "quantidade_usada": 10, "tipo_usc": "especial"},
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["quantidade_usada"] == 6.7  # 10 x 0.67
        assert resp.json()["tipo_usc"] == "especial"
        assert resp.json()["quantidade_pecas"] == 10
        assert resp.json()["fator_usc"] == 0.67

        item = next(i for i in os_gestor_client.get(f"/api/os/{os_id}").json()["materiais"]["itens"] if i["produto_id"] == 8)
        assert item["aplicado"] == 6.7
        assert item["aplicado_especial"] == 6.7
        assert item["aplicado_normal"] == 0.0

    def test_lancamento_usc_normal_converte(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        db_fake._dados["produtos"].append(
            {
                "id": 8,
                "codigo": "GRP-01",
                "nome": "Graparina",
                "unidade": "pç",
                "preco_unitario": 0.48,
                "qtd_usc_especial": 0.67,
                "ativo": True,
            }
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        resp = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 8, "quantidade_usada": 10, "tipo_usc": "normal"},
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["quantidade_usada"] == 4.8  # 10 x 0.48
        assert resp.json()["quantidade_pecas"] == 10
        assert resp.json()["fator_usc"] == 0.48

    def test_lancamento_grava_codigo_servico_segundo_tipo(self, os_gestor_client, db_fake):
        """O mesmo serviço tem códigos distintos por tipo; o lançamento grava o
        snapshot do código correspondente à escolha (normal/especial)."""
        _seed_cenario(db_fake)
        db_fake._dados["produtos"].append(
            {
                "id": 8,
                "codigo": "GRP-01",
                "codigo_especial": "GRP-ESP",
                "nome": "Graparina",
                "unidade": "pç",
                "preco_unitario": 0.48,
                "qtd_usc_especial": 0.67,
                "ativo": True,
            }
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        normal = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 8, "quantidade_usada": 2, "tipo_usc": "normal"},
        )
        assert normal.status_code == 201, normal.text
        assert normal.json()["codigo_servico"] == "GRP-01"

        especial = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 8, "quantidade_usada": 2, "tipo_usc": "especial"},
        )
        assert especial.status_code == 201, especial.text
        assert especial.json()["codigo_servico"] == "GRP-ESP"

        # O detalhe devolve o código em cada lançamento individual.
        detalhe = os_gestor_client.get(f"/api/os/{os_id}").json()
        codigos = [l["codigo_servico"] for l in detalhe["ultimos_lancamentos"]]
        assert sorted(codigos) == ["GRP-01", "GRP-ESP"]

        # O resumo agrupa por (tipo, fator, código) — cada linha do relatório
        # carrega o código do lançamento original.
        resumo = detalhe["materiais"]["itens"]
        item = next(i for i in resumo if i["produto_id"] == 8)
        detalhes = sorted(item["detalhe"], key=lambda d: d["tipo"])
        assert [(d["codigo_servico"], d["tipo"]) for d in detalhes] == [
            ("GRP-ESP", "especial"),
            ("GRP-01", "normal"),
        ]

    def test_lancamento_especial_sem_codigo_proprio_usa_normal(self, os_gestor_client, db_fake):
        """Fallback: serviço sem codigo_especial cadastrado grava o código normal."""
        _seed_cenario(db_fake)
        db_fake._dados["produtos"].append(
            {
                "id": 8,
                "codigo": "GRP-01",
                "nome": "Graparina",
                "unidade": "pç",
                "preco_unitario": 0.48,
                "qtd_usc_especial": 0.67,
                "ativo": True,
            }
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        resp = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 8, "quantidade_usada": 10, "tipo_usc": "especial"},
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["codigo_servico"] == "GRP-01"

    def test_lancamento_usc_zero_mantem_quantidade_bruta(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        db_fake._dados["produtos"].append(
            {
                "id": 8,
                "codigo": "LEG-01",
                "nome": "Serviço Legado",
                "unidade": "UN",
                "preco_unitario": 0,
                "qtd_usc_especial": 0,
                "ativo": True,
            }
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        resp = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 8, "quantidade_usada": 3},
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["quantidade_usada"] == 3  # sem fator, mantém o bruto
        assert resp.json()["tipo_usc"] == "normal"
        assert resp.json()["quantidade_pecas"] == 3
        assert resp.json()["fator_usc"] == 0

    def test_lancamento_especial_sem_cadastro_rejeitado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        # Produto 7 não possui Qtd USC especial.
        resp = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 7, "quantidade_usada": 1, "tipo_usc": "especial"},
        )
        assert resp.status_code == 400
        assert "especial" in resp.json()["detail"].lower()

    def test_lancamento_tipo_usc_invalido_rejeitado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        resp = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 7, "quantidade_usada": 1, "tipo_usc": "dupla"},
        )
        assert resp.status_code == 400

    def test_detalhe_inclui_ultimos_lancamentos_com_tipo(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        db_fake._dados["produtos"].append(
            {
                "id": 8,
                "codigo": "GRP-01",
                "nome": "Graparina",
                "unidade": "pç",
                "preco_unitario": 0.48,
                "qtd_usc_especial": 0.67,
                "ativo": True,
            }
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 2})
        os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 8, "quantidade_usada": 10, "tipo_usc": "especial"})

        detalhe = os_gestor_client.get(f"/api/os/{os_id}").json()
        lancamentos = detalhe["ultimos_lancamentos"]
        assert len(lancamentos) == 2
        tipos = {l["tipo_usc"] for l in lancamentos}
        assert tipos == {"normal", "especial"}
        quantidades = sorted(l["quantidade_usada"] for l in lancamentos)
        assert quantidades == [6.7, 80.0]  # 10x0.67 especial e 2x40 normal

    def test_listar_materiais_traz_todos_com_autor_e_produto(self, os_gestor_client, db_fake):
        """A lista completa devolve TODOS os lançamentos (não só os últimos),
        com produto embutido e autor, para corrigir lançamentos antigos."""
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        for _ in range(12):
            assert os_gestor_client.post(
                f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 1}
            ).status_code == 201
        # Datas distintas para validar a ordenação (mais recente primeiro).
        for i, m in enumerate(db_fake._dados["os_materiais"]):
            m["data_lancamento"] = f"2026-09-{10 + i:02d}T10:00:00Z"

        resp = os_gestor_client.get(f"/api/os/{os_id}/materiais")
        assert resp.status_code == 200, resp.text
        dados = resp.json()
        assert dados["total"] == 12
        assert len(dados["lancamentos"]) == 12
        assert dados["lancamentos"][0]["data_lancamento"] == "2026-09-21T10:00:00Z"
        assert dados["lancamentos"][0]["produtos"]["nome"] == "Cimento CP-II 50kg"
        assert dados["lancamentos"][0]["usuario_email"]

        # O detalhe expõe o contador e a lista completa dos lançamentos
        # (a tela mostra todos, não apenas os 10 últimos).
        detalhe = os_gestor_client.get(f"/api/os/{os_id}").json()
        assert detalhe["materiais"]["total_lancamentos"] == 12
        assert len(detalhe["ultimos_lancamentos"]) == 12
        assert detalhe["ultimos_lancamentos"][0]["data_lancamento"] == "2026-09-21T10:00:00Z"

    def test_listar_materiais_campo_ve_apenas_propria_equipe(self, os_gestor_client, os_campo_client, db_fake):
        """A lista completa é acessível ao campo na O.S da própria equipe (para
        estornar e relançar), e bloqueada nas O.S de outra equipe."""
        _seed_cenario(db_fake)
        os_propria = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        os_outra = _criar_os(os_gestor_client, equipe_id=200).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_propria}/status", json={"novo_status": "aberta"}).status_code == 200
        assert os_gestor_client.put(f"/api/os/{os_outra}/status", json={"novo_status": "aberta"}).status_code == 200
        assert os_gestor_client.post(
            f"/api/os/{os_propria}/materiais", json={"produto_id": 7, "quantidade_usada": 1}
        ).status_code == 201

        resp = os_campo_client.get(f"/api/os/{os_propria}/materiais")
        assert resp.status_code == 200, resp.text
        assert resp.json()["total"] == 1
        assert resp.json()["lancamentos"][0]["produtos"]["nome"] == "Cimento CP-II 50kg"

        resp_outra = os_campo_client.get(f"/api/os/{os_outra}/materiais")
        assert resp_outra.status_code == 403

    def test_editar_material_mantem_fator_registrado(self, os_gestor_client, db_fake):
        """Corrigir peças no MESMO tipo mantém o fator registrado no lançamento
        (mudanças posteriores no cadastro não reescrevem o já lançado)."""
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        lanc = os_gestor_client.post(
            f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 2}
        ).json()
        assert lanc["quantidade_usada"] == 80.0

        resp = os_gestor_client.patch(
            f"/api/os/{os_id}/materiais/{lanc['id']}",
            json={"quantidade_pecas": 3, "tipo_usc": "normal"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["quantidade_usada"] == 120.0  # 3 x 40 (fator registrado)
        assert body["quantidade_pecas"] == 3
        assert body["fator_usc"] == 40
        assert body["produto_nome"] == "Cimento CP-II 50kg"

        item = next(
            i for i in os_gestor_client.get(f"/api/os/{os_id}").json()["materiais"]["itens"] if i["produto_id"] == 7
        )
        assert item["aplicado"] == 120.0

    def test_editar_material_troca_tipo_usa_fator_do_cadastro(self, os_gestor_client, db_fake):
        """Trocar normal -> especial usa o fator vigente do cadastro para o novo
        tipo e atualiza o snapshot do código."""
        _seed_cenario(db_fake)
        db_fake._dados["produtos"].append(
            {
                "id": 8,
                "codigo": "GRP-01",
                "codigo_especial": "GRP-ESP",
                "nome": "Graparina",
                "unidade": "pç",
                "preco_unitario": 0.48,
                "qtd_usc_especial": 0.67,
                "ativo": True,
            }
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        lanc = os_gestor_client.post(
            f"/api/os/{os_id}/materiais", json={"produto_id": 8, "quantidade_usada": 10, "tipo_usc": "normal"}
        ).json()
        assert lanc["quantidade_usada"] == 4.8  # 10 x 0.48

        resp = os_gestor_client.patch(
            f"/api/os/{os_id}/materiais/{lanc['id']}",
            json={"quantidade_pecas": 10, "tipo_usc": "especial"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["quantidade_usada"] == 6.7  # 10 x 0.67
        assert body["fator_usc"] == 0.67
        assert body["tipo_usc"] == "especial"
        assert body["codigo_servico"] == "GRP-ESP"

    def test_editar_material_especial_sem_cadastro_rejeitado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        lanc = os_gestor_client.post(
            f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 1}
        ).json()
        resp = os_gestor_client.patch(
            f"/api/os/{os_id}/materiais/{lanc['id']}",
            json={"quantidade_pecas": 1, "tipo_usc": "especial"},
        )
        assert resp.status_code == 400
        assert "especial" in resp.json()["detail"].lower()

    def test_editar_material_restrito_ao_gestor(self, os_gestor_client, os_campo_client, db_fake):
        """Edição de lançamento é exclusiva do GESTOR: o campo corrige pelo
        fluxo estornar + lançar de novo. O gestor edita em qualquer status."""
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "em_andamento"}).status_code == 200

        lanc = os_gestor_client.post(
            f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 1}
        ).json()

        # Campo não edita NEM em O.S em execução da própria equipe (403).
        resp_campo = os_campo_client.patch(
            f"/api/os/{os_id}/materiais/{lanc['id']}",
            json={"quantidade_pecas": 2, "tipo_usc": "normal"},
        )
        assert resp_campo.status_code == 403

        # Gestor edita (inclusive em O.S já encerrada).
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "concluida"}).status_code == 200
        resp_gestor = os_gestor_client.patch(
            f"/api/os/{os_id}/materiais/{lanc['id']}",
            json={"quantidade_pecas": 2, "tipo_usc": "normal"},
        )
        assert resp_gestor.status_code == 200, resp_gestor.text
        assert resp_gestor.json()["quantidade_usada"] == 80.0

    def test_editar_material_de_outra_os_retorna_404(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_a = _criar_os(os_gestor_client).json()["id"]
        os_b = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_a}/status", json={"novo_status": "aberta"})
        os_gestor_client.put(f"/api/os/{os_b}/status", json={"novo_status": "aberta"})

        lanc = os_gestor_client.post(
            f"/api/os/{os_a}/materiais", json={"produto_id": 7, "quantidade_usada": 1}
        ).json()
        resp = os_gestor_client.patch(
            f"/api/os/{os_b}/materiais/{lanc['id']}",
            json={"quantidade_pecas": 2, "tipo_usc": "normal"},
        )
        assert resp.status_code == 404

    def test_resumo_detalhe_nao_muda_com_cadastro_alterado(self, os_gestor_client, db_fake):
        """O relatório usa o fator REGISTRADO no lançamento: alterar o cadastro
        do serviço depois não muda o que já foi lançado."""
        _seed_cenario(db_fake)
        db_fake._dados["produtos"].append(
            {
                "id": 8,
                "codigo": "ROCA-01",
                "nome": "Limpeza ou Roçada de Capoeira",
                "unidade": "UN",
                "preco_unitario": 6.66,
                "qtd_usc_especial": 0,
                "tipo": "construcao",
                "ativo": True,
            }
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        resp = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 8, "quantidade_usada": 2, "tipo_usc": "normal"},
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["quantidade_usada"] == 13.32  # 2 x 6.66

        # Mudança posterior no cadastro não pode alterar o lançamento registrado.
        atualizado = os_gestor_client.put(
            "/api/os/produtos/8",
            json={
                "nome": "Limpeza ou Roçada de Capoeira",
                "codigo": "ROCA-01",
                "unidade": "UN",
                "preco_unitario": 9.99,
                "qtd_usc_especial": 0,
                "tipo": "construcao",
            },
        )
        assert atualizado.status_code == 200, atualizado.text

        item = next(
            i for i in os_gestor_client.get(f"/api/os/{os_id}").json()["materiais"]["itens"] if i["produto_id"] == 8
        )
        assert item["aplicado"] == 13.32
        assert item["aplicado_normal"] == 13.32
        assert item["detalhe"] == [{"tipo": "normal", "fator": 6.66, "codigo_servico": "ROCA-01", "pecas": 2.0, "total": 13.32}]

        # Relatório continua saindo com os valores registrados.
        pdf = os_gestor_client.get(f"/api/os/{os_id}/pdf")
        assert pdf.status_code == 200, pdf.text
        assert pdf.content.startswith(b"%PDF")

    def test_resumo_mistura_fatores_apos_mudanca_de_cadastro(self, os_gestor_client, db_fake):
        """Cadastro alterado no meio da execução: o detalhe mantém uma linha por
        fator registrado, cada uma consistente (peças x USC = total)."""
        _seed_cenario(db_fake)
        db_fake._dados["produtos"].append(
            {
                "id": 8,
                "codigo": "ROCA-01",
                "nome": "Limpeza ou Roçada de Capoeira",
                "unidade": "UN",
                "preco_unitario": 6.66,
                "qtd_usc_especial": 0,
                "tipo": "construcao",
                "ativo": True,
            }
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"})

        os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 8, "quantidade_usada": 2})
        os_gestor_client.put(
            "/api/os/produtos/8",
            json={
                "nome": "Limpeza ou Roçada de Capoeira",
                "codigo": "ROCA-01",
                "unidade": "UN",
                "preco_unitario": 9.99,
                "qtd_usc_especial": 0,
                "tipo": "construcao",
            },
        )
        os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 8, "quantidade_usada": 1})

        item = next(
            i for i in os_gestor_client.get(f"/api/os/{os_id}").json()["materiais"]["itens"] if i["produto_id"] == 8
        )
        assert item["aplicado"] == 23.31  # 13.32 + 9.99
        assert item["detalhe"] == [
            {"tipo": "normal", "fator": 6.66, "codigo_servico": "ROCA-01", "pecas": 2.0, "total": 13.32},
            {"tipo": "normal", "fator": 9.99, "codigo_servico": "ROCA-01", "pecas": 1.0, "total": 9.99},
        ]

    def test_lancamento_bloqueado_fora_de_execucao(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]  # rascunho
        resp = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 1})
        assert resp.status_code == 400

    def test_gestor_lanca_material_em_os_concluida(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os_aberta_em_andamento(os_gestor_client)
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "concluida"}).status_code == 200

        resp = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 2})
        assert resp.status_code == 201, resp.text

        item = next(i for i in os_gestor_client.get(f"/api/os/{os_id}").json()["materiais"]["itens"] if i["produto_id"] == 7)
        assert item["aplicado"] == 80.0  # 2 peças x Qtd USC 40

    def test_gestor_lanca_material_em_os_cancelada(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        assert (
            os_gestor_client.put(
                f"/api/os/{os_id}/status",
                json={"novo_status": "cancelada", "justificativa": "Cliente desistiu do serviço nesta obra."},
            ).status_code
            == 200
        )

        resp = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 1})
        assert resp.status_code == 201, resp.text

    def test_campo_nao_lanca_material_em_os_concluida(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "em_andamento"}).status_code == 200
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "concluida"}).status_code == 200

        resp = os_campo_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 1})
        assert resp.status_code == 400

    def test_campo_nao_lanca_material_em_os_cancelada(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "em_andamento"}).status_code == 200
        assert (
            os_gestor_client.put(
                f"/api/os/{os_id}/status",
                json={"novo_status": "cancelada", "justificativa": "Cliente desistiu do serviço nesta obra."},
            ).status_code
            == 200
        )

        resp = os_campo_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 2})
        assert resp.status_code == 400

    def test_campo_nao_acessa_os_de_outra_equipe(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        # O gestor cria as O.S; o campo só acessa a da própria equipe (100).
        os_propria = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        os_outros = _criar_os(os_gestor_client, equipe_id=200).json()["id"]

        assert os_campo_client.get(f"/api/os/{os_propria}").status_code == 200
        resp = os_campo_client.get(f"/api/os/{os_outros}")
        assert resp.status_code == 403

        resp_status = os_campo_client.put(f"/api/os/{os_outros}/status", json={"novo_status": "aberta"})
        assert resp_status.status_code == 403

    def test_campo_ve_apenas_sua_equipe_na_listagem(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        propria = _criar_os(os_gestor_client, equipe_id=100).json()["id"]  # própria equipe
        _criar_os(os_gestor_client, equipe_id=200)  # outra equipe
        # O campo só enxerga O.S em execução (aberta/em_andamento) da própria equipe.
        os_gestor_client.put(f"/api/os/{propria}/status", json={"novo_status": "aberta"})

        lista = os_campo_client.get("/api/os/").json()
        assert len(lista) == 1
        assert lista[0]["id"] == propria

    def test_campo_ignora_os_encerradas_e_rascunho(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        em_andamento = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        concluida = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        cancelada = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        rascunho = _criar_os(os_gestor_client, equipe_id=100).json()["id"]

        os_gestor_client.put(f"/api/os/{em_andamento}/status", json={"novo_status": "aberta"})
        os_campo_client.post(f"/api/os/{em_andamento}/apontamentos", json={"acao": "play"})  # -> em_andamento

        os_gestor_client.put(f"/api/os/{concluida}/status", json={"novo_status": "aberta"})
        os_campo_client.post(f"/api/os/{concluida}/apontamentos", json={"acao": "play"})
        os_gestor_client.put(f"/api/os/{concluida}/status", json={"novo_status": "concluida"})
        # Cancelada sai da tela do campo (como as concluídas).
        os_gestor_client.put(
            f"/api/os/{cancelada}/status",
            json={"novo_status": "cancelada", "justificativa": "Cliente desistiu do serviço nesta obra."},
        )

        ids = [os["id"] for os in os_campo_client.get("/api/os/").json()]
        assert em_andamento in ids
        assert concluida not in ids
        assert cancelada not in ids
        assert rascunho not in ids

    def test_campo_nao_cria_os(self, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        resp = _criar_os(os_campo_client, equipe_id=100)
        assert resp.status_code == 403

    def test_campo_cancela_os_com_justificativa(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        # Campo avança a O.S até em_andamento (execução).
        assert os_campo_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        os_campo_client.post(f"/api/os/{os_id}/apontamentos", json={"acao": "play"})
        # Sem justificativa o cancelamento é recusado.
        resp = os_campo_client.put(f"/api/os/{os_id}/status", json={"novo_status": "cancelada"})
        assert resp.status_code == 422
        # Com justificativa o campo cancela a O.S da própria equipe.
        resp = os_campo_client.put(
            f"/api/os/{os_id}/status",
            json={"novo_status": "cancelada", "justificativa": "Cliente desistiu do serviço nesta obra."},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "cancelada"

    def test_gestor_apenas_os_ve_todas_as_equipes(self, client, db_fake):
        """Um usuário com somente a permissão 'os' é gestor do módulo."""
        from tests.conftest import _criar_e_logar

        _seed_cenario(db_fake)
        gestor_os = _criar_e_logar(
            client,
            db_fake,
            95,
            "Gestor Somente OS",
            "gestor.sos@munaretto.com",
            "senhaSos123",
            ["os"],
        )
        _criar_os(gestor_os, equipe_id=200)  # equipe que ele não integra
        lista = gestor_os.get("/api/os/").json()
        assert len(lista) == 1

    def test_campo_com_permissao_de_gestao_nao_ve_os_de_outra_equipe(self, client, os_gestor_client, db_fake):
        """Permissão extra (dashboard/configuracoes) NÃO amplia o acesso do
        usuário de campo às O.S de outras equipes."""
        from tests.conftest import _criar_e_logar

        _seed_cenario(db_fake)
        # Mesmo funcionário 10 (equipe 100), mas com permissão extra de gestão.
        campo = _criar_e_logar(
            client,
            db_fake,
            96,
            "Campo com Dashboard",
            "campo.dash@munaretto.com",
            "senhaDash123",
            ["os_campo", "dashboard"],
            funcionario_id=10,
        )
        propria = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        alheia = _criar_os(os_gestor_client, equipe_id=200).json()["id"]
        assert os_gestor_client.put(f"/api/os/{propria}/status", json={"novo_status": "aberta"}).status_code == 200
        assert os_gestor_client.put(f"/api/os/{alheia}/status", json={"novo_status": "aberta"}).status_code == 200

        lista = campo.get("/api/os/").json()
        assert [o["id"] for o in lista] == [propria]
        assert campo.get(f"/api/os/{alheia}").status_code == 403
        assert campo.put(f"/api/os/{alheia}/status", json={"novo_status": "em_andamento"}).status_code == 403

    def test_campo_nao_acessa_cadastros_de_apoio(self, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        # O catálogo de serviços é necessário ao campo (lançamento na O.S);
        # obras/equipes e mutações continuam restritas ao gestor.
        assert os_campo_client.get("/api/os/produtos").status_code == 200
        assert os_campo_client.get("/api/os/obras").status_code == 403
        assert os_campo_client.get("/api/os/equipes").status_code == 403
        assert os_campo_client.post("/api/os/produtos", json={"nome": "X", "tipo": "construcao"}).status_code == 403

    def test_campo_nao_edita_os(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        resp = os_campo_client.put(f"/api/os/{os_id}", json={"descricao_escopo": "alterada"})
        assert resp.status_code == 403

    def test_campo_imprime_modelo_da_propria_equipe(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100, tipo="construcao").json()["id"]
        resp = os_campo_client.get(f"/api/os/{os_id}/imprimir")
        assert resp.status_code == 200, resp.text
        assert resp.content.startswith(b"%PDF")

    def test_endpoint_exige_permissao_do_modulo(self, client):
        # Usuário sem nenhuma permissão em 'os' recebe 403 antes dos handlers.
        resp = client.get("/api/os/")
        assert resp.status_code == 401  # nem logado está (sem token)

    def test_detalhe_carrega_com_relacoes(self, os_gestor_client, db_fake):
        """O detalhe usa select com embedded resources (obras/equipes) — o fake
        não resolve a relação, mas garante que o endpoint responde 200."""
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        resp = os_gestor_client.get(f"/api/os/{os_id}")
        assert resp.status_code == 200, resp.text
        assert resp.json()["equipe_id"] == 100

    def test_transicoes_endpoint_e_fonte_unica(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = os_gestor_client.get("/api/os/transicoes")
        assert resp.status_code == 200, resp.text
        corpo = resp.json()
        assert corpo["transicoes"]["rascunho"] == ["aberta", "cancelada"]
        assert corpo["transicoes"]["em_andamento"] == ["cancelada", "concluida"]
        # Reabertura desativada: encerradas não voltam ao funil.
        assert corpo["transicoes"]["concluida"] == []
        assert corpo["transicoes"]["cancelada"] == []
        assert "em_andamento" in corpo["status_validos"]
        assert "impedida" not in corpo["status_validos"]
        assert "linha_viva" in corpo["tipos"]

    def test_listagem_paginada_traz_total_no_header(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        for _ in range(3):
            _criar_os(os_gestor_client)
        resp = os_gestor_client.get("/api/os/?limit=2&offset=0")
        assert resp.status_code == 200
        assert resp.headers.get("X-Total-Count") == "3"
        assert len(resp.json()) == 2

        resp2 = os_gestor_client.get("/api/os/?limit=2&offset=2")
        assert len(resp2.json()) == 1


class TestBuscaListagem:
    """Busca do Kanban: código/escopo + nome do cliente e Nota PS."""

    def _seed_os_com_clientes(self, db_fake):
        _seed_cenario(db_fake)
        db = db_fake._dados
        db["clientes"].append(
            {"id": 2, "nome": "Cooperativa Aurora", "cpf_cnpj": "00000000000",
             "nota_ps": "PS-7788", "endereco": "Rua B, 200", "ativo": True,
             "data_cadastro": "2026-01-01T00:00:00Z"}
        )
        db["obras"].append(
            {"id": 6, "cliente_id": 2, "nome": "9876543210", "ativo": True,
             "created_at": "2026-01-01T00:00:00Z"}
        )
        base = {
            "obra_id": 5, "status": "aberta", "prioridade": "media",
            "descricao_escopo": "Serviço de rotina.",
            "custo_mo_orcado": 0, "created_at": "2026-01-01T00:00:00Z",
        }
        # O fake não resolve embedded resources no select: as linhas já são
        # semeadas com a estrutura aninhada que o PostgREST devolveria.
        db["ordens_servico"].extend([
            {"id": 1, "codigo": "OS-2026-0001", **base,
             "obras": {"id": 5, "nome": "Obra Central", "cliente_id": 1,
                       "clientes": {"nome": "Cliente Teste", "nota_ps": None}}},
            {"id": 2, "codigo": "OS-2026-0002", **base, "obra_id": 6,
             "obras": {"id": 6, "nome": "9876543210", "cliente_id": 2,
                       "clientes": {"nome": "Cooperativa Aurora", "nota_ps": "PS-7788"}}},
        ])

    def test_busca_por_nome_do_cliente(self, os_gestor_client, db_fake):
        self._seed_os_com_clientes(db_fake)
        resp = os_gestor_client.get("/api/os/?busca=aurora")
        assert resp.status_code == 200
        dados = resp.json()
        assert [d["id"] for d in dados] == [2]

    def test_busca_por_nota_ps(self, os_gestor_client, db_fake):
        self._seed_os_com_clientes(db_fake)
        resp = os_gestor_client.get("/api/os/?busca=ps-7788")
        assert resp.status_code == 200
        dados = resp.json()
        assert [d["id"] for d in dados] == [2]
        assert resp.headers.get("X-Total-Count") == "1"

    def test_busca_por_codigo_da_obra(self, os_gestor_client, db_fake):
        self._seed_os_com_clientes(db_fake)
        dados = os_gestor_client.get("/api/os/?busca=9876543210").json()
        assert [d["id"] for d in dados] == [2]

    def test_busca_por_codigo_continua_funcionando(self, os_gestor_client, db_fake):
        self._seed_os_com_clientes(db_fake)
        dados = os_gestor_client.get("/api/os/?busca=OS-2026-0001").json()
        assert [d["id"] for d in dados] == [1]


class TestFiltroDataListagem:
    """Filtro do quadro pela data de execução (prazo_entrega)."""

    def _seed_os_com_prazos(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        for prazo in ("2026-10-05", "2026-10-15", "2026-10-25", None):
            resp = _criar_os(os_gestor_client, prazo_entrega=prazo)
            assert resp.status_code == 201, resp.text

    def test_data_de_filtra_a_partir_da_data(self, os_gestor_client, db_fake):
        self._seed_os_com_prazos(os_gestor_client, db_fake)
        resp = os_gestor_client.get("/api/os/?data_de=2026-10-15")
        assert resp.status_code == 200
        assert sorted(d["prazo_entrega"] for d in resp.json()) == ["2026-10-15", "2026-10-25"]
        assert resp.headers.get("X-Total-Count") == "2"

    def test_data_ate_filtra_ate_a_data(self, os_gestor_client, db_fake):
        self._seed_os_com_prazos(os_gestor_client, db_fake)
        resp = os_gestor_client.get("/api/os/?data_ate=2026-10-15")
        assert resp.status_code == 200
        assert sorted(d["prazo_entrega"] for d in resp.json()) == ["2026-10-05", "2026-10-15"]
        assert resp.headers.get("X-Total-Count") == "2"

    def test_intervalo_de_datas(self, os_gestor_client, db_fake):
        self._seed_os_com_prazos(os_gestor_client, db_fake)
        resp = os_gestor_client.get("/api/os/?data_de=2026-10-06&data_ate=2026-10-24")
        assert resp.status_code == 200
        assert [d["prazo_entrega"] for d in resp.json()] == ["2026-10-15"]
        assert resp.headers.get("X-Total-Count") == "1"

    def test_sem_data_fica_fora_do_filtro(self, os_gestor_client, db_fake):
        self._seed_os_com_prazos(os_gestor_client, db_fake)
        resp = os_gestor_client.get("/api/os/?data_de=2026-01-01&data_ate=2026-12-31")
        assert resp.status_code == 200
        assert all(d["prazo_entrega"] for d in resp.json())
        assert len(resp.json()) == 3


class TestEdicaoEValidacao:
    def test_editar_campos_basicos(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]

        resp = os_gestor_client.put(
            f"/api/os/{os_id}",
            json={"descricao_escopo": "Escopo revisado", "prioridade": "baixa"},
        )
        assert resp.status_code == 200, resp.text

        detalhe = os_gestor_client.get(f"/api/os/{os_id}").json()
        assert detalhe["descricao_escopo"] == "Escopo revisado"
        assert detalhe["prioridade"] == "baixa"

    def test_hora_invalida_rejeitada(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = _criar_os(os_gestor_client, hora_desligar="8h30")
        assert resp.status_code == 422

    def test_prazo_invalido_rejeitado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = _criar_os(os_gestor_client, prazo_entrega="31/12/2026")
        assert resp.status_code == 422

    def test_hora_valida_aceita(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = _criar_os(os_gestor_client, hora_desligar="08:30", hora_religar="17:45")
        assert resp.status_code == 201, resp.text


class TestModeloImpressao:
    def test_criar_os_salva_dados_do_modelo(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = _criar_os(
            os_gestor_client,
            tipo="linha_viva",
            agencia="CDA 12",
            municipio="Concórdia",
            local_servico="Rua das Flores, 100",
            bt_energizado=True,
            at_energizado_bloqueio=False,
            hora_desligar="08:00",
            hora_religar="17:00",
            alimentador="AL-01",
            chave="CH-334",
            obs="Portão aberto",
        )
        assert resp.status_code == 201, resp.text
        dados = resp.json()
        assert dados["tipo"] == "linha_viva"
        assert dados["agencia"] == "CDA 12"
        assert dados["municipio"] == "Concórdia"
        assert dados["local_servico"] == "Rua das Flores, 100"
        assert dados["bt_energizado"] is True
        assert dados["at_energizado_bloqueio"] is False
        assert dados["hora_desligar"] == "08:00"
        assert dados["chave"] == "CH-334"

    def test_tipo_invalido_e_rejeitado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = _criar_os(os_gestor_client, tipo="outro")
        assert resp.status_code == 400

    def test_imprimir_gera_pdf_do_modelo(self, os_gestor_client, db_fake, monkeypatch):
        _seed_cenario(db_fake)
        # Equipe A (id 100) ganha número e o líder de campo vira encarregado.
        db_fake._dados["equipes"][0]["numero"] = "12204"
        os_id = _criar_os(os_gestor_client, equipe_id=100, tipo="construcao").json()["id"]

        def _converter_fake(docx_path, out_dir):
            destino = os.path.join(out_dir, "modelo_fake.pdf")
            with open(destino, "wb") as f:
                f.write(b"%PDF-1.4 fake")
            return destino

        monkeypatch.setattr("utils.modelo_os.convert_docx_to_pdf", _converter_fake)

        resp = os_gestor_client.get(f"/api/os/{os_id}/imprimir")
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"] == "application/pdf"
        assert resp.content.startswith(b"%PDF")

        # Registro legado sem equipe (anterior à regra): o modelo ainda é
        # gerado com capa mínima (equipe/encarregado/membros em branco).
        legado_id = 880
        db_fake._dados["ordens_servico"].append(
            {
                "id": legado_id,
                "codigo": "OS-2025-0880",
                "obra_id": 5,
                "equipe_id": None,
                "tipo": "construcao",
                "status": "rascunho",
                "prioridade": "media",
                "created_at": "2026-01-01T00:00:00Z",
            }
        )
        resp2 = os_gestor_client.get(f"/api/os/{legado_id}/imprimir")
        assert resp2.status_code == 200, resp2.text

    def test_imprimir_usa_data_de_execucao_no_campo_data(self, os_gestor_client, db_fake):
        """O campo 'Data' do modelo impresso é a data de execução
        (prazo_entrega) — nunca a data de criação/abertura da O.S."""
        _seed_cenario(db_fake)
        criada = _criar_os(os_gestor_client, tipo="construcao", prazo_entrega="2026-12-31").json()
        assert not criada.get("data_abertura")  # rascunho nasce sem abertura

        resp = os_gestor_client.get(f"/api/os/{criada['id']}/imprimir")
        assert resp.status_code == 200, resp.text

        import pymupdf

        doc = pymupdf.open(stream=resp.content, filetype="pdf")
        texto = "\n".join(pagina.get_text() for pagina in doc)
        assert "31/12/2026" in texto

    def test_imprimir_sem_data_de_execucao_nao_herda_criacao(self, os_gestor_client, db_fake):
        """Sem data de execução o campo 'Data' sai no placeholder — a data de
        criação/abertura gravada na O.S não vaza para o modelo impresso."""
        _seed_cenario(db_fake)
        criada = _criar_os(os_gestor_client, tipo="construcao", prazo_entrega=None).json()
        # Emula o banco antigo: a coluna data_abertura vinha com a data de
        # criação por causa do DEFAULT CURRENT_TIMESTAMP (removido no schema).
        registro = next(o for o in db_fake._dados["ordens_servico"] if o["id"] == criada["id"])
        registro["data_abertura"] = "2026-03-04T08:00:00+00:00"
        registro["created_at"] = "2026-03-04T08:00:00+00:00"

        resp = os_gestor_client.get(f"/api/os/{criada['id']}/imprimir")
        assert resp.status_code == 200, resp.text

        import pymupdf

        doc = pymupdf.open(stream=resp.content, filetype="pdf")
        texto = "\n".join(pagina.get_text() for pagina in doc)
        assert "__/__/____" in texto
        assert "04/03/2026" not in texto

    def test_imprimir_branco_sai_so_com_equipe_e_membros(self, os_gestor_client, db_fake):
        """Impressão de emergência: campos vazios, apenas equipe/encarregado/membros."""
        _seed_cenario(db_fake)
        db_fake._dados["equipes"][0]["numero"] = "12204"

        resp = os_gestor_client.get(
            "/api/os/imprimir-branco", params={"equipe_id": 100, "tipo": "construcao"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"] == "application/pdf"
        assert resp.content.startswith(b"%PDF")

        import pymupdf

        doc = pymupdf.open(stream=resp.content, filetype="pdf")
        texto = "\n".join(pagina.get_text() for pagina in doc)
        # Só a identificação da equipe sai preenchida...
        assert "12204" in texto
        assert "Líder de Campo" in texto
        # ...o restante fica em branco para preenchimento manual.
        assert "__/__/____" in texto
        assert "__:__" in texto

    def test_imprimir_branco_linha_viva(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = os_gestor_client.get(
            "/api/os/imprimir-branco", params={"equipe_id": 100, "tipo": "linha_viva"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.content.startswith(b"%PDF")

    def test_imprimir_branco_exige_gestor(self, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        resp = os_campo_client.get("/api/os/imprimir-branco", params={"equipe_id": 100})
        assert resp.status_code == 403

    def test_imprimir_branco_tipo_invalido(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = os_gestor_client.get(
            "/api/os/imprimir-branco", params={"equipe_id": 100, "tipo": "outro"}
        )
        assert resp.status_code == 400

    def test_imprimir_branco_equipe_inexistente(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        resp = os_gestor_client.get("/api/os/imprimir-branco", params={"equipe_id": 999})
        assert resp.status_code == 404

    def test_modelo_construcao_campo_agencia_sem_cda(self, os_gestor_client, db_fake):
        """O campo Agência do modelo de construção mostra apenas o valor
        digitado, dentro da caixa — sem o rótulo 'CDA' sobrescrito."""
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, tipo="construcao", agencia="AG-01").json()["id"]

        resp = os_gestor_client.get(f"/api/os/{os_id}/imprimir")
        assert resp.status_code == 200, resp.text

        import pymupdf

        doc = pymupdf.open(stream=resp.content, filetype="pdf")
        palavras = [
            (round(w[0], 1), round(w[1], 1), w[4])
            for w in doc[0].get_text("words")
            if 62 <= w[1] <= 66  # linha do cabeçalho (y)
        ]

        valor = [p for p in palavras if p[2].replace("\u2010", "-").replace("\u2011", "-") == "AG-01"]
        assert valor, f"Valor da agência não encontrado no cabeçalho: {palavras}"
        assert abs(valor[0][0] - 542.0) <= 2.0  # dentro da caixa (x 540.1–572)

        cda = [p for p in palavras if p[2] == "CDA" and 545 <= p[0] <= 552]
        assert not cda, f"Rótulo 'CDA' ainda presente no cabeçalho: {cda}"


class TestDesligamento:
    """Solicitação de Desligamento anexada ao modelo da O.S (modo gestor)."""

    def _seed_substituto(self, db_fake, nota_ps="400774969"):
        """Segundo membro (não líder) na Equipe A + Nota PS no cliente da obra."""
        db = db_fake._dados
        db["funcionarios"].append(
            {"id": 11, "nome": "Membro Substituto", "cpf": "22222222222", "ativo": True}
        )
        db["equipe_membros"].append(
            {"id": 2, "equipe_id": 100, "funcionario_id": 11, "lider": False}
        )
        db["equipes"][0]["numero"] = "12102"
        db["clientes"][0]["nota_ps"] = nota_ps

    @staticmethod
    def _texto_do_pdf(resp):
        import pymupdf

        doc = pymupdf.open(stream=resp.content, filetype="pdf")
        texto = "\n".join(pagina.get_text() for pagina in doc).replace("\u2010", "-")
        return doc, texto

    @staticmethod
    def _valor_na_linha(doc, pagina, y_min, y_max, x_min=140.0):
        """Palavras de uma linha de valor da desligamento (à direita do rótulo)."""
        return " ".join(
            w[4]
            for w in doc[pagina].get_text("words")
            if y_min <= w[1] <= y_max and w[0] >= x_min
        )

    def test_imprimir_com_desligamento_mescla_folha_da_celesc(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        self._seed_substituto(db_fake)
        os_id = _criar_os(
            os_gestor_client,
            equipe_id=100,
            agencia="CDA",
            municipio="Ponte Serrada",
            local_servico="25 DE MAIO",
            descricao_escopo="LIGAÇÃO NOVA",
            hora_desligar="13:00",
            hora_religar="17:00",
            alimentador="FGS01",
            chave="FU 82027",
        ).json()["id"]

        resp = os_gestor_client.get(
            f"/api/os/{os_id}/imprimir",
            params={"incluir_desligamento": "true", "substituto_id": 11},
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"] == "application/pdf"

        doc, texto = self._texto_do_pdf(resp)
        assert doc.page_count == 3  # 2 páginas do modelo Construção + desligamento
        assert "Solicitação de Desligamento" in texto
        assert "400774969" in texto  # Projeto (Sap) = Nota PS do cliente
        assert "Líder de Campo" in texto  # encarregado
        assert "Membro Substituto" in texto  # substituto escolhido
        assert "12102" in texto
        assert "13:00" in texto and "17:00" in texto
        assert "FGS01" in texto and "FU 82027" in texto
        assert "Ponte Serrada" in texto
        # Campo "Obra:" mostra a descrição do serviço (escopo), não o nome da obra.
        assert self._valor_na_linha(doc, 2, 236, 248) == "LIGAÇÃO NOVA"

    def test_desligamento_obra_usa_nome_da_obra_sem_escopo(self, os_gestor_client, db_fake):
        """Sem descrição de serviço, o campo 'Obra' cai para o nome da obra."""
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100, descricao_escopo="").json()["id"]

        resp = os_gestor_client.get(
            f"/api/os/{os_id}/imprimir", params={"incluir_desligamento": "true"}
        )
        assert resp.status_code == 200, resp.text

        doc, _texto = self._texto_do_pdf(resp)
        assert self._valor_na_linha(doc, 2, 236, 248) == "Obra Central"

    def test_desligamento_projeto_sap_usa_nome_da_obra_sem_cliente(self, os_gestor_client, db_fake):
        """Obra de terceiros (Celesc), sem cliente no cadastro: a Nota PS da
        obra (obras.nome) é usada como Projeto (Sap)."""
        _seed_cenario(db_fake)
        db_fake._dados["obras"].append(
            {
                "id": 6,
                "cliente_id": None,
                "cliente_celesc": "Celesc",
                "nome": "9876543210",
                "ativo": True,
                "created_at": "2026-01-01T00:00:00Z",
            }
        )
        os_id = _criar_os(os_gestor_client, obra_id=6, equipe_id=100).json()["id"]

        resp = os_gestor_client.get(
            f"/api/os/{os_id}/imprimir", params={"incluir_desligamento": "true"}
        )
        assert resp.status_code == 200, resp.text

        _doc, texto = self._texto_do_pdf(resp)
        assert "9876543210" in texto

    def test_desligamento_substituto_fora_da_equipe_rejeitado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        self._seed_substituto(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]

        resp = os_gestor_client.get(
            f"/api/os/{os_id}/imprimir",
            params={"incluir_desligamento": "true", "substituto_id": 999},
        )
        assert resp.status_code == 400
        assert "membros da equipe" in resp.json()["detail"]

    def test_desligamento_substituto_nao_pode_ser_o_encarregado(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        self._seed_substituto(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]

        resp = os_gestor_client.get(
            f"/api/os/{os_id}/imprimir",
            params={"incluir_desligamento": "true", "substituto_id": 10},
        )
        assert resp.status_code == 400
        assert "diferente do encarregado" in resp.json()["detail"]

    def test_desligamento_exige_equipe_vinculada(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        # Registro legado sem equipe (anterior à obrigatoriedade no cadastro).
        os_id = 881
        db_fake._dados["ordens_servico"].append(
            {
                "id": os_id,
                "codigo": "OS-2025-0881",
                "obra_id": 5,
                "equipe_id": None,
                "tipo": "construcao",
                "status": "rascunho",
                "prioridade": "media",
                "created_at": "2026-01-01T00:00:00Z",
            }
        )

        resp = os_gestor_client.get(
            f"/api/os/{os_id}/imprimir", params={"incluir_desligamento": "true"}
        )
        assert resp.status_code == 400
        assert "Vincule uma equipe" in resp.json()["detail"]

    def test_desligamento_exige_gestor(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]

        resp = os_campo_client.get(
            f"/api/os/{os_id}/imprimir", params={"incluir_desligamento": "true"}
        )
        assert resp.status_code == 403

    def test_imprimir_sem_desligamento_ignora_parametros(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        self._seed_substituto(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]

        resp = os_gestor_client.get(
            f"/api/os/{os_id}/imprimir", params={"substituto_id": 11}
        )
        assert resp.status_code == 200, resp.text

        doc, texto = self._texto_do_pdf(resp)
        assert doc.page_count == 2
        assert "Solicitação de Desligamento" not in texto


def test_detalhe_nao_quebra_com_cronometro_aberto_de_timestamp_invalido(os_gestor_client, db_fake):
    """Um apontamento aberto com 'inicio' ausente/inválido no banco não pode
    derrubar o detalhe da O.S (regressão do erro 'Erro ao obter detalhes')."""
    _seed_cenario(db_fake)
    os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]

    db_fake._dados["os_apontamentos"].append(
        {
            "id": 1,
            "os_id": os_id,
            "funcionario_id": 10,
            "inicio": "valor-que-nao-e-timestamp",
            "fim": None,
            "minutos_trabalhados": None,
        }
    )

    resp = os_gestor_client.get(f"/api/os/{os_id}")
    assert resp.status_code == 200, resp.text
    detalhe = resp.json()
    assert detalhe["mao_de_obra"]["total_horas"] == 0
    assert detalhe["cronometro_aberto"] is not None


def test_detalhe_tenta_novamente_em_falha_transitoria_de_conexao(os_gestor_client, db_fake, monkeypatch):
    """Queda de conexão com o banco ('server disconnected') é transitória:
    o detalhe da O.S deve ser tentado uma segunda vez antes de falhar."""
    import routers.os as routers_os

    _seed_cenario(db_fake)
    os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]

    original = routers_os._obter_detalhe_os
    chamadas = {"n": 0}

    def _queimar_na_primeira(db, usuario, os_id):
        chamadas["n"] += 1
        if chamadas["n"] == 1:
            raise RuntimeError("Server disconnected")
        return original(db, usuario, os_id)

    monkeypatch.setattr(routers_os, "_obter_detalhe_os", _queimar_na_primeira)

    resp = os_gestor_client.get(f"/api/os/{os_id}")
    assert resp.status_code == 200, resp.text
    assert chamadas["n"] == 2

    # Erro não-transitório (ex.: bug) não é repetido: falha direto com
    # mensagem GENÉRICA (não vaza a exceção interna).
    def _falha_permanente(db, usuario, os_id):
        raise RuntimeError("divisão por zero no cálculo")

    monkeypatch.setattr(routers_os, "_obter_detalhe_os", _falha_permanente)
    resp2 = os_gestor_client.get(f"/api/os/{os_id}")
    assert resp2.status_code == 500
    assert resp2.json()["detail"] == "Erro ao obter detalhes da O.S."
    assert "divisão" not in resp2.json()["detail"]


# ---------------------------------------------------------------------------
# Catálogo de serviços por contrato (tipo de O.S)
# ---------------------------------------------------------------------------


def _seed_servicos_por_contrato(db_fake):
    """Serviço legado (sem tipo), de construção e de manutenção."""
    db = db_fake._dados
    db["produtos"].append(
        {"id": 8, "codigo": "SVC-LG", "nome": "Serviço Legado", "unidade": "UN",
         "preco_unitario": 10, "ativo": True, "tipo": None}
    )
    db["produtos"].append(
        {"id": 9, "codigo": "SVC-C", "nome": "Serviço Construção", "unidade": "UN",
         "preco_unitario": 20, "ativo": True, "tipo": "construcao"}
    )
    db["produtos"].append(
        {"id": 10, "codigo": "SVC-M", "nome": "Serviço Manutenção", "unidade": "UN",
         "preco_unitario": 30, "ativo": True, "tipo": "manutencao"}
    )


def _abrir_os(client, os_id):
    assert client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200


def test_lancar_servico_de_outro_contrato_rejeitado(os_gestor_client, db_fake):
    _seed_cenario(db_fake)
    _seed_servicos_por_contrato(db_fake)
    # O.S de CONSTRUÇÃO: serviço de manutenção não pode ser lançado.
    os_id = _criar_os(os_gestor_client).json()["id"]  # tipo default = construcao
    _abrir_os(os_gestor_client, os_id)

    resp = os_gestor_client.post(
        f"/api/os/{os_id}/materiais", json={"produto_id": 10, "quantidade_usada": 1}
    )
    assert resp.status_code == 422
    assert "contrato de Manutenção" in resp.json()["detail"]
    assert "Construção" in resp.json()["detail"]


def test_lancar_servico_do_contrato_ok(os_gestor_client, db_fake):
    _seed_cenario(db_fake)
    _seed_servicos_por_contrato(db_fake)
    os_id = _criar_os(os_gestor_client).json()["id"]  # construcao
    _abrir_os(os_gestor_client, os_id)

    resp = os_gestor_client.post(
        f"/api/os/{os_id}/materiais", json={"produto_id": 9, "quantidade_usada": 2}
    )
    assert resp.status_code == 201, resp.text


def test_lancar_servico_legado_vale_para_qualquer_contrato(os_gestor_client, db_fake):
    _seed_cenario(db_fake)
    _seed_servicos_por_contrato(db_fake)
    # O.S de LINHA VIVA: serviço legado (sem tipo) é aceito.
    os_id = _criar_os(os_gestor_client, tipo="linha_viva").json()["id"]
    _abrir_os(os_gestor_client, os_id)

    resp = os_gestor_client.post(
        f"/api/os/{os_id}/materiais", json={"produto_id": 8, "quantidade_usada": 1}
    )
    assert resp.status_code == 201, resp.text


def test_cadastro_servico_exige_contrato(os_gestor_client, db_fake):
    _seed_cenario(db_fake)

    # Sem contrato → 422.
    resp = os_gestor_client.post(
        "/api/os/produtos", json={"nome": "Serviço sem contrato", "unidade": "UN", "preco_unitario": 5}
    )
    assert resp.status_code == 422

    # Contrato inválido → 422.
    resp = os_gestor_client.post(
        "/api/os/produtos", json={"nome": "Inválido", "unidade": "UN", "tipo": "outro"}
    )
    assert resp.status_code == 422

    # Contrato válido → 201.
    resp = os_gestor_client.post(
        "/api/os/produtos", json={"nome": "Serviço Construção", "unidade": "UN", "preco_unitario": 15,
                                  "qtd_usc_especial": 3, "tipo": "construcao"}
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["tipo"] == "construcao"
    assert resp.json()["preco_unitario"] == 15
    assert resp.json()["qtd_usc_especial"] == 3


def test_cadastro_servico_com_codigos_normal_e_especial(os_gestor_client, db_fake):
    _seed_cenario(db_fake)

    resp = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Corte e religação", "codigo": "CR-01", "codigo_especial": "CR-ESP",
              "unidade": "UN", "preco_unitario": 0.48, "qtd_usc_especial": 0.67,
              "tipo": "manutencao"},
    )
    assert resp.status_code == 201, resp.text
    corpo = resp.json()
    assert corpo["codigo"] == "CR-01"
    assert corpo["codigo_especial"] == "CR-ESP"

    # O fake não aplica default de coluna; alinha com o banco real (ativo=true).
    next(p for p in db_fake._dados["produtos"] if p["id"] == corpo["id"])["ativo"] = True

    # Busca por nome ou por qualquer um dos códigos encontra o serviço.
    for termo in ("Corte", "CR-01", "CR-ESP"):
        busca = os_gestor_client.get(f"/api/os/produtos?busca={termo}")
        assert busca.status_code == 200
        assert {p["id"] for p in busca.json()} == {corpo["id"]}, termo

    # Espaços nas bordas dos códigos são removidos (e vazio vira nulo).
    resp2 = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Serviço com espaços", "codigo": "  ESP-DOIS  ", "codigo_especial": "  ",
              "tipo": "construcao"},
    )
    assert resp2.status_code == 201, resp2.text
    assert resp2.json()["codigo"] == "ESP-DOIS"
    assert resp2.json()["codigo_especial"] is None


def test_cadastro_servico_rejeita_codigo_duplicado_entre_campos(os_gestor_client, db_fake):
    """Códigos compartilham um namespace único: um código não pode ser o
    normal de um serviço e o especial de outro."""
    _seed_cenario(db_fake)

    a = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Serviço A", "codigo": "ABC-1", "tipo": "construcao"},
    )
    assert a.status_code == 201, a.text

    # Serviço B tenta usar "ABC-1" como código ESPECIAL -> conflito.
    b = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Serviço B", "codigo_especial": "ABC-1", "tipo": "construcao"},
    )
    assert b.status_code == 400
    assert "ABC-1" in b.json()["detail"]

    # Um serviço não pode ter o código normal igual ao especial.
    c = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Serviço C", "codigo": "XYZ", "codigo_especial": "XYZ", "tipo": "construcao"},
    )
    assert c.status_code == 400

    # Editar o PRÓPRIO registro mantendo os códigos é permitido.
    ed = os_gestor_client.put(
        f"/api/os/produtos/{a.json()['id']}",
        json={"nome": "Serviço A editado", "codigo": "ABC-1", "codigo_especial": "ABC-ESP",
              "tipo": "construcao"},
    )
    assert ed.status_code == 200, ed.text
    assert ed.json()["codigo_especial"] == "ABC-ESP"


def test_lancar_servico_de_outro_contrato_rejeitado_m_lv(os_gestor_client, db_fake):
    """Contratos INDEPENDENTES: manutenção e linha viva NÃO compartilham
    catálogo — lançamento cruzado é rejeitado nos dois sentidos (422)."""
    _seed_cenario(db_fake)
    _seed_servicos_por_contrato(db_fake)
    db_fake._dados["produtos"].append(
        {"id": 11, "codigo": "SVC-LV", "nome": "Serviço Linha Viva", "unidade": "UN",
         "preco_unitario": 40, "ativo": True, "tipo": "linha_viva"}
    )

    # O.S de LINHA VIVA tentando lançar serviço de MANUTENÇÃO (produto 10).
    os_lv = _criar_os(os_gestor_client, tipo="linha_viva").json()["id"]
    _abrir_os(os_gestor_client, os_lv)
    resp = os_gestor_client.post(
        f"/api/os/{os_lv}/materiais", json={"produto_id": 10, "quantidade_usada": 1}
    )
    assert resp.status_code == 422, resp.text

    # O.S de MANUTENÇÃO tentando lançar serviço de LINHA VIVA (produto 11).
    os_m = _criar_os(os_gestor_client, tipo="manutencao").json()["id"]
    _abrir_os(os_gestor_client, os_m)
    resp2 = os_gestor_client.post(
        f"/api/os/{os_m}/materiais", json={"produto_id": 11, "quantidade_usada": 1}
    )
    assert resp2.status_code == 422, resp2.text


def test_listar_servicos_contratos_independentes(os_gestor_client, db_fake):
    """Filtro por tipo ESTRITO: cada contrato retorna apenas o SEU catálogo
    (+ legados); manutenção e linha viva não se misturam."""
    _seed_cenario(db_fake)
    _seed_servicos_por_contrato(db_fake)
    db_fake._dados["produtos"].append(
        {"id": 11, "codigo": "SVC-LV", "nome": "Serviço Linha Viva", "unidade": "UN",
         "preco_unitario": 40, "ativo": True, "tipo": "linha_viva"}
    )

    lv = os_gestor_client.get("/api/os/produtos?tipo=linha_viva")
    assert lv.status_code == 200
    ids_lv = {p["id"] for p in lv.json()}
    assert 8 in ids_lv and 11 in ids_lv  # legado + linha viva
    assert 9 not in ids_lv               # construção isolada
    assert 10 not in ids_lv              # manutenção NÃO entra no catálogo de linha viva

    man = os_gestor_client.get("/api/os/produtos?tipo=manutencao")
    ids_man = {p["id"] for p in man.json()}
    assert 8 in ids_man and 10 in ids_man
    assert 9 not in ids_man
    assert 11 not in ids_man

    constr = os_gestor_client.get("/api/os/produtos?tipo=construcao")
    ids_constr = {p["id"] for p in constr.json()}
    assert 8 in ids_constr and 9 in ids_constr
    assert {10, 11}.isdisjoint(ids_constr)


def test_cadastro_mesmo_codigo_em_contratos_diferentes_coexiste(os_gestor_client, db_fake):
    """Contratos independentes: o MESMO código pode ser cadastrado em contratos
    diferentes; duplicar no MESMO contrato é rejeitado."""
    _seed_cenario(db_fake)

    m = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Serviço compartilhado", "codigo": "653608", "tipo": "manutencao"},
    )
    assert m.status_code == 201, m.text

    lv = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Serviço compartilhado", "codigo": "653608", "tipo": "linha_viva"},
    )
    assert lv.status_code == 201, lv.text  # catálogo de outro contrato: permitido

    ct = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Serviço compartilhado", "codigo": "653608", "tipo": "construcao"},
    )
    assert ct.status_code == 201, ct.text

    # Mesmo código no MESMO contrato: bloqueado.
    dup = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Outro", "codigo": "653608", "tipo": "manutencao"},
    )
    assert dup.status_code == 400

    # Código normal de um contrato NÃO colide com código de outro contrato,
    # mas colide com legado (tipo NULL), que vale para todos.
    legado = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Legado", "codigo": "LEG-9", "tipo": "manutencao"},
    )
    assert legado.status_code == 201, legado.text
    db_fake._dados["produtos"].append(
        {"id": 999, "codigo": "LEG-9", "nome": "Legado sem contrato", "unidade": "UN",
         "preco_unitario": 1, "ativo": True, "tipo": None}
    )
    bloqueado = os_gestor_client.post(
        "/api/os/produtos",
        json={"nome": "Colide com legado", "codigo": "LEG-9", "tipo": "linha_viva"},
    )
    assert bloqueado.status_code == 400


def test_listar_servicos_filtra_por_contrato_incluindo_legados(os_gestor_client, db_fake):
    _seed_cenario(db_fake)
    _seed_servicos_por_contrato(db_fake)

    resp = os_gestor_client.get("/api/os/produtos?tipo=construcao")
    assert resp.status_code == 200
    ids = {p["id"] for p in resp.json()}
    assert 7 in ids   # produto do seed (legado, sem tipo)
    assert 8 in ids   # legado
    assert 9 in ids   # construção
    assert 10 not in ids  # manutenção fica de fora

    # Sem filtro traz tudo.
    resp2 = os_gestor_client.get("/api/os/produtos")
    assert len(resp2.json()) == 4


def test_listar_produtos_retorna_catalogo_completo_acima_de_50(os_gestor_client, db_fake):
    """O catálogo alimenta cadastro, lançamento e Modo Campo: listar_produtos
    NÃO pode truncar em 50 (regressão: serviços além do corte sumiam da busca)."""
    dados = db_fake._dados["produtos"]
    for i in range(1, 121):
        dados.append(
            {
                "id": i,
                "codigo": f"COD-{i:03d}",
                "codigo_especial": None,
                "nome": f"Serviço de catálogo número {i:03d}",
                "unidade": "UN",
                "preco_unitario": 1.0,
                "qtd_usc_especial": 0.0,
                "tipo": "manutencao" if i % 20 == 0 else None,  # 6 de manutenção
                "ativo": True,
            }
        )

    todos = os_gestor_client.get("/api/os/produtos")
    assert todos.status_code == 200
    assert len(todos.json()) == 120

    constr = os_gestor_client.get("/api/os/produtos?tipo=construcao")
    assert constr.status_code == 200
    assert len(constr.json()) == 114  # 120 - 6 (manutenção)

    manu = os_gestor_client.get("/api/os/produtos?tipo=manutencao")
    assert len(manu.json()) == 120  # legados (tipo None) valem para manutenção

    # Busca por código além do antigo corte de 50 agora retorna o serviço.
    busca = os_gestor_client.get("/api/os/produtos?busca=COD-119")
    assert busca.status_code == 200
    assert [p["codigo"] for p in busca.json()] == ["COD-119"]


def test_listagem_status_multiplo_encerradas(os_gestor_client, db_fake):
    """Listagem aceita status múltiplo (Encerradas: concluida,cancelada)."""
    _seed_cenario(db_fake)
    destinos = ["concluida", "concluida", "cancelada"]
    for destino in destinos:
        os_id = _criar_os(os_gestor_client).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "em_andamento"}).status_code == 200
        extra = {"justificativa": "Cliente desistiu do serviço nesta obra."} if destino == "cancelada" else {}
        payload = {"novo_status": destino, **extra}
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json=payload).status_code == 200

    resp = os_gestor_client.get("/api/os/?status=concluida,cancelada&limit=100")
    assert resp.status_code == 200, resp.text
    encerradas = resp.json()
    assert {o["status"] for o in encerradas} == {"concluida", "cancelada"}
    assert len(encerradas) == 3

    # Valor único (usado pelos chips do quadro) continua funcionando.
    unico = os_gestor_client.get("/api/os/?status=cancelada")
    assert len(unico.json()) == 1


# ---------------------------------------------------------------------------
# Exclusão de O.S (gestor; rascunho ou encerradas)
# ---------------------------------------------------------------------------


class _S3Vazio:
    def delete_object(self, **kwargs):
        return {}


def _monkeypatch_s3(monkeypatch):
    monkeypatch.setattr("routers.os.get_s3_client", lambda: _S3Vazio())
    monkeypatch.setattr("routers.os.bucket", lambda: "bucket-teste")


def test_excluir_os_rascunho(os_gestor_client, db_fake, monkeypatch):
    _seed_cenario(db_fake)
    _monkeypatch_s3(monkeypatch)
    os_id = _criar_os(os_gestor_client).json()["id"]

    resp = os_gestor_client.delete(f"/api/os/{os_id}")
    assert resp.status_code == 200, resp.text

    lista = os_gestor_client.get("/api/os/").json()
    assert all(o["id"] != os_id for o in lista)


def test_excluir_os_concluida_e_cancelada(os_gestor_client, db_fake, monkeypatch):
    _seed_cenario(db_fake)
    _monkeypatch_s3(monkeypatch)
    for destino in ("concluida", "cancelada"):
        os_id = _criar_os(os_gestor_client).json()["id"]
        if destino == "concluida":
            assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
            assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "em_andamento"}).status_code == 200
            extra = {}
        else:
            extra = {"justificativa": "Cliente desistiu do serviço nesta obra."}
        payload = {"novo_status": destino, **extra}
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json=payload).status_code == 200
        resp = os_gestor_client.delete(f"/api/os/{os_id}")
        assert resp.status_code == 200, resp.text


def test_excluir_os_em_andamento_bloqueada(os_gestor_client, db_fake, monkeypatch):
    _seed_cenario(db_fake)
    _monkeypatch_s3(monkeypatch)
    os_id = _criar_os(os_gestor_client).json()["id"]
    assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
    assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "em_andamento"}).status_code == 200

    resp = os_gestor_client.delete(f"/api/os/{os_id}")
    assert resp.status_code == 400
    assert "rascunho" in resp.json()["detail"]

    # A O.S continua existindo
    assert os_gestor_client.get(f"/api/os/{os_id}").status_code == 200


def test_excluir_os_campo_negado(os_gestor_client, os_campo_client, db_fake, monkeypatch):
    _seed_cenario(db_fake)
    _monkeypatch_s3(monkeypatch)
    os_id = _criar_os(os_gestor_client).json()["id"]
    resp = os_campo_client.delete(f"/api/os/{os_id}")
    assert resp.status_code == 403


def test_excluir_os_inexistente(os_gestor_client, db_fake, monkeypatch):
    _seed_cenario(db_fake)
    _monkeypatch_s3(monkeypatch)
    resp = os_gestor_client.delete("/api/os/999999")
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Obras com Cliente Celesc (sem cadastro de clientes)
# ---------------------------------------------------------------------------


def _injetar_cliente_cadastro(db_fake):
    db_fake._dados["clientes"].append(
        {
            "id": 55,
            "nome": "Construtora Alfa",
            "cpf_cnpj": "00000000000000",
            "nota_ps": "PS-ALFA-1",
            "endereco": "Av. Central, 100",
            "cidade": "Lages",
            "ativo": True,
        }
    )


def test_criar_obra_cliente_celesc_sem_cadastro(os_gestor_client, db_fake):
    _seed_cenario(db_fake)
    resp = os_gestor_client.post(
        "/api/os/obras",
        json={
            "cliente_id": None,
            "cliente_celesc": "Celesc - Regional X",
            "nome": "PS-TESTE-901",
            "cidade": "Florianópolis",
            "endereco": "Rodovia BR-101",
        },
    )
    assert resp.status_code == 201, resp.text
    obra = resp.json()
    assert obra["cliente_id"] is None
    assert obra["cliente_celesc"] == "Celesc - Regional X"


def test_criar_obra_com_cliente_do_cadastro(os_gestor_client, db_fake):
    _seed_cenario(db_fake)
    _injetar_cliente_cadastro(db_fake)
    resp = os_gestor_client.post(
        "/api/os/obras",
        json={"cliente_id": 55, "cliente_celesc": None, "nome": "PS-ALFA-1", "cidade": None, "endereco": None},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["cliente_id"] == 55


def test_criar_obra_sem_cliente_rejeitado(os_gestor_client, db_fake):
    _seed_cenario(db_fake)
    resp = os_gestor_client.post(
        "/api/os/obras",
        json={"cliente_id": None, "cliente_celesc": None, "nome": "PS-SEMCLIENTE", "cidade": None, "endereco": None},
    )
    assert resp.status_code == 400


def test_criar_obra_ambos_clientes_rejeitado(os_gestor_client, db_fake):
    _seed_cenario(db_fake)
    resp = os_gestor_client.post(
        "/api/os/obras",
        json={"cliente_id": 1, "cliente_celesc": "Celesc", "nome": "PS-AMBOS", "cidade": None, "endereco": None},
    )
    assert resp.status_code == 400


def test_atualizar_obra_vincula_cliente_cadastro_depois(os_gestor_client, db_fake):
    _seed_cenario(db_fake)
    criada = os_gestor_client.post(
        "/api/os/obras",
        json={"cliente_id": None, "cliente_celesc": "Celesc Regional", "nome": "PS-TROCA", "cidade": None, "endereco": None},
    ).json()
    _injetar_cliente_cadastro(db_fake)

    resp = os_gestor_client.put(
        f"/api/os/obras/{criada['id']}",
        json={"cliente_id": 55, "cliente_celesc": None, "nome": "PS-TROCA", "cidade": None, "endereco": None},
    )
    assert resp.status_code == 200, resp.text
    obra = resp.json()
    assert obra["cliente_id"] == 55
    assert obra["cliente_celesc"] is None


def test_listar_obras_filtra_por_cliente_celesc(os_gestor_client, db_fake):
    _seed_cenario(db_fake)
    os_gestor_client.post(
        "/api/os/obras",
        json={"cliente_id": None, "cliente_celesc": "Celesc Regional Sul", "nome": "PS-CEL-1", "cidade": None, "endereco": None},
    )
    # O fake nǜo aplica os defaults do banco (ativo=true) no insert.
    db_fake._dados["obras"][-1]["ativo"] = True
    resp = os_gestor_client.get("/api/os/obras?busca=Regional Sul")
    assert resp.status_code == 200, resp.text
    assert any(o["cliente_celesc"] == "Celesc Regional Sul" for o in resp.json())


# ---------------------------------------------------------------------------
# Concorrência de status e sanidade de apontamentos (A1/A3)
# ---------------------------------------------------------------------------


class TestStatusTransicaoAtomica:
    """A1: update de status com condição de estado (read-modify-write atômico).

    O fake serializa as requisições, então a corrida real (ler estado antigo e
    atualizar depois que outro dispositivo mudou) é emulada gravando a mudança
    do "outro dispositivo" no instante do UPDATE.
    """

    def test_mudanca_concorrente_recebe_409(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200

        # "Outro dispositivo" aplica a transição no meio da requisição (entre a
        # leitura/validação e o update do primeiro).
        real_table = db_fake.table

        def _table_com_corrida(nome):
            q = real_table(nome)
            if nome != "ordens_servico":
                return q
            execucao_original = q.execute

            def execute():
                if q._update_payload is not None:
                    linha = next(o for o in db_fake._dados["ordens_servico"] if o["id"] == os_id)
                    linha["status"] = "em_andamento"
                return execucao_original()

            q.execute = execute
            return q

        db_fake.table = _table_com_corrida

        resp = os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "em_andamento"})
        assert resp.status_code == 409
        assert "alterada por outra pessoa" in resp.json()["detail"]
        # O estado final é o do vencedor da corrida (não foi sobrescrito).
        linha = next(o for o in db_fake._dados["ordens_servico"] if o["id"] == os_id)
        assert linha["status"] == "em_andamento"


class TestApontamentoHorasSanidade:
    """A3: H.H. bloqueado em rascunho e parâmetros de origem restritos na web."""

    def test_play_em_rascunho_rejeitado(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]  # nasce em 'rascunho'

        resp = os_campo_client.post(f"/api/os/{os_id}/apontamentos", json={"acao": "play"})
        assert resp.status_code == 400
        assert "rascunho" in resp.json()["detail"].lower()
        assert db_fake._dados["os_apontamentos"] == []

    def test_web_nao_aceita_inicio_fim(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        assert os_campo_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200

        resp = os_campo_client.post(
            f"/api/os/{os_id}/apontamentos?inicio=2026-08-28T08:00:00Z&fim=2026-08-28T10:00:00Z",
            json={"acao": "play"},
        )
        assert resp.status_code == 400
        assert "sincronização offline" in resp.json()["detail"]
        assert db_fake._dados["os_apontamentos"] == []

# ---------------------------------------------------------------------------
# Lote 3 - robustez (busca sanitizada, rollback/retry da criação, membros)
# ---------------------------------------------------------------------------


def test_busca_com_caracteres_da_gramatica_postgrest_nao_derruba(os_gestor_client, db_fake):
    """Busca com '(', ')' e ',' não pode virar 500 (gramática do or_ do PostgREST)."""
    _seed_cenario(db_fake)
    os_id = _criar_os(os_gestor_client).json()["id"]

    for termo in ("OS-2026-(0", "a,b", "código)", "1.5", "x%y"):
        resp = os_gestor_client.get(f"/api/os/?busca={termo}")
        assert resp.status_code == 200, f"busca '{termo}' -> {resp.status_code}"

    resp = os_gestor_client.get("/api/os/?busca=OS-2026-(0")
    assert resp.status_code == 200
    assert any(o["id"] == os_id for o in resp.json())


def test_criar_os_faz_rollback_se_snapshot_falhar(os_gestor_client, db_fake, monkeypatch):
    """Falha no snapshot do checklist não pode deixar O.S órfã/parcial."""
    import routers.os as routers_os

    _seed_cenario(db_fake)

    def _snapshot_que_estoura(db, os_id):
        raise RuntimeError("falha de banco no snapshot")

    monkeypatch.setattr(routers_os, "snapshot_checklist", _snapshot_que_estoura)

    resp = _criar_os(os_gestor_client)
    assert resp.status_code == 500
    assert db_fake._dados["ordens_servico"] == []  # rollback removeu a O.S
    assert db_fake._dados["os_historico"] == []


def test_criar_os_retenta_quando_codigo_colide_no_insert(os_gestor_client, db_fake, monkeypatch):
    """Corrida TOCTOU do código: colisão no INSERT (não só na leitura) regenera
    o código em vez de devolver 500."""
    import routers.os as routers_os

    _seed_cenario(db_fake)
    # Outra O.S (criação concorrente) já tomou o próximo código sequencial.
    db_fake._dados["ordens_servico"].append(
        {"id": 99, "codigo": "OS-2026-0001", "obra_id": 5, "status": "rascunho", "prioridade": "alta"}
    )
    codigos = iter(["OS-2026-0001", "OS-2026-0002", "OS-2026-0003"])
    monkeypatch.setattr(routers_os, "_gerar_codigo_os", lambda db: next(codigos))

    real_table = db_fake.table

    def _table_com_unique(nome):
        q = real_table(nome)
        if nome != "ordens_servico":
            return q
        insert_original = q.insert

        def insert(payload):
            itens = payload if isinstance(payload, list) else [payload]
            for it in itens:
                if any(r.get("codigo") == it.get("codigo") for r in db_fake._dados["ordens_servico"]):
                    raise Exception('duplicate key value violates unique constraint (SQLSTATE 23505)')
            return insert_original(payload)

        q.insert = insert
        return q

    db_fake.table = _table_com_unique

    resp = _criar_os(os_gestor_client)
    assert resp.status_code == 201, resp.text
    assert resp.json()["codigo"] == "OS-2026-0002"
    codigos_gravados = [o["codigo"] for o in db_fake._dados["ordens_servico"]]
    assert codigos_gravados.count("OS-2026-0001") == 1  # sem duplicar a concorrente


def test_upload_foto_acima_do_limite_rejeitado_sem_gravar(os_gestor_client, db_fake):
    """Foto acima de 15 MB é recusada pela leitura limitada (antes do B2)."""
    from tests.test_checklist_os import _seed_modelos

    _seed_cenario(db_fake)
    _seed_modelos(db_fake)
    os_id = _criar_os(os_gestor_client).json()["id"]
    item = None
    for it in db_fake._dados["os_checklist_itens"]:
        if it["os_id"] == os_id:
            item = it
            break

    grande = b"x" * (15 * 1024 * 1024 + 1)
    resp = os_gestor_client.post(
        f"/api/os/{os_id}/checklist/{item['id']}/foto",
        files={"arquivo": ("grande.jpg", grande, "image/jpeg")},
    )
    assert resp.status_code == 400
    assert "15 MB" in resp.json()["detail"]
    assert db_fake._dados["os_fotos"] == []

def test_equipe_recusa_membro_inexistente(os_gestor_client, db_fake):
    """_gravar_membros valida a existência dos funcionários ANTES de gravar."""
    _seed_cenario(db_fake)
    antes = len(db_fake._dados["equipe_membros"])
    resp = os_gestor_client.post(
        "/api/os/equipes", json={"nome": "Equipe Inexistente", "membro_ids": [9999], "lider_id": 9999}
    )
    assert resp.status_code == 400
    assert "não encontrado" in resp.json()["detail"]
    # Nenhum vínculo foi gravado (nem a equipe).
    assert len(db_fake._dados["equipe_membros"]) == antes
    assert all(e["nome"] != "Equipe Inexistente" for e in db_fake._dados["equipes"])


def test_equipe_mudanca_de_membros_aplica_diferenca_sem_recriar(os_gestor_client, db_fake):
    """Troca de membros preserva os vínculos mantidos (diff, sem delete+insert
    total que poderia deixar a equipe vazia em falha parcial)."""
    _seed_cenario(db_fake)
    db_fake._dados["funcionarios"].append({"id": 11, "nome": "Membro 2", "cpf": "22222222222", "ativo": True})

    criada = os_gestor_client.post(
        "/api/os/equipes", json={"nome": "Equipe Lote3", "membro_ids": [10], "lider_id": 10}
    )
    assert criada.status_code == 201, criada.text
    eq_id = criada.json()["id"]
    linha10 = next(m for m in db_fake._dados["equipe_membros"] if m["funcionario_id"] == 10 and m["equipe_id"] == eq_id)

    # Entra o membro 11 e a liderança muda (10 continua na equipe).
    r = os_gestor_client.put(
        f"/api/os/equipes/{eq_id}", json={"nome": "Equipe Lote3", "membro_ids": [10, 11], "lider_id": 11}
    )
    assert r.status_code == 200, r.text
    linhas = [m for m in db_fake._dados["equipe_membros"] if m["equipe_id"] == eq_id]
    assert {m["funcionario_id"] for m in linhas} == {10, 11}
    atual_10 = next(m for m in linhas if m["funcionario_id"] == 10)
    assert atual_10["id"] == linha10["id"]  # vínculo mantido, não recriado
    assert atual_10["lider"] is False
    assert next(m for m in linhas if m["funcionario_id"] == 11)["lider"] is True

    # Sai o 10: a equipe fica só com o 11 (mantido).
    r2 = os_gestor_client.put(
        f"/api/os/equipes/{eq_id}", json={"nome": "Equipe Lote3", "membro_ids": [11], "lider_id": 11}
    )
    assert r2.status_code == 200, r2.text
    assert {m["funcionario_id"] for m in db_fake._dados["equipe_membros"] if m["equipe_id"] == eq_id} == {11}

class TestReaberturaDesativada:
    """Reabertura de O.S encerrada foi DESATIVADA: encerradas não voltam ao
    funil; o gestor corrige lançamentos/estornos em qualquer status."""

    def test_reabertura_de_concluida_bloqueada(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os_aberta_em_andamento(os_gestor_client)
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "concluida"}).status_code == 200

        resp = os_gestor_client.put(
            f"/api/os/{os_id}/status",
            json={"novo_status": "aberta", "justificativa": "Cliente pediu retorno da equipe para acabamento."},
        )
        assert resp.status_code == 422
        assert "Transição inválida" in resp.json()["detail"]
        assert os_gestor_client.get(f"/api/os/{os_id}").json()["status"] == "concluida"

    def test_reabertura_de_cancelada_bloqueada(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        assert (
            os_gestor_client.put(
                f"/api/os/{os_id}/status",
                json={"novo_status": "cancelada", "justificativa": "Cliente desistiu do serviço nesta obra."},
            ).status_code
            == 200
        )
        resp = os_gestor_client.put(
            f"/api/os/{os_id}/status",
            json={"novo_status": "aberta", "justificativa": "Cancelamento indevido; O.S volta para análise."},
        )
        assert resp.status_code == 422
        assert os_gestor_client.get(f"/api/os/{os_id}").json()["status"] == "cancelada"

    def test_transicoes_nao_oferecem_reabertura(self, os_gestor_client):
        transicoes = os_gestor_client.get("/api/os/transicoes").json()["transicoes"]
        assert transicoes["concluida"] == []
        assert transicoes["cancelada"] == []


def test_editar_os_parcial_nao_zera_campos_omissos(os_gestor_client, db_fake):
    """PUT parcial (só escopo) não pode zerar tipo/prioridade etc (exclude_unset)."""
    _seed_cenario(db_fake)
    os_id = _criar_os(os_gestor_client).json()["id"]  # tipo construcao, prioridade alta

    resp = os_gestor_client.put(f"/api/os/{os_id}", json={"descricao_escopo": "Novo escopo parcial."})
    assert resp.status_code == 200, resp.text
    detalhe = os_gestor_client.get(f"/api/os/{os_id}").json()
    assert detalhe["descricao_escopo"] == "Novo escopo parcial."
    assert detalhe["tipo"] == "construcao"
    assert detalhe["prioridade"] == "alta"
    assert detalhe["custo_mo_orcado"] == 5000


def test_enviar_foto_normaliza_nome_do_arquivo(os_gestor_client, db_fake, monkeypatch):
    """Nome de arquivo do cliente vira apenas basename (sem caminho) e truncado."""
    from tests.test_checklist_os import _FakeS3

    _seed_cenario(db_fake)
    os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]

    fake = _FakeS3()
    monkeypatch.setattr("routers.os.get_s3_client", lambda: fake)
    monkeypatch.setattr("routers.os.bucket", lambda: "bucket-teste")

    resp = os_gestor_client.post(
        f"/api/os/{os_id}/fotos",
        files={"arquivo": ("..\\\\..\\\\..\\\\x.jpg", b"\xff\xd8\xff\xe0 fake jpeg", "image/jpeg")},
    )
    assert resp.status_code == 201, resp.text
    gravada = db_fake._dados["os_fotos"][-1]
    assert gravada["nome_original"] == "x.jpg"  # basename, sem navegar diretórios


def test_enviar_foto_persiste_data_real_da_captura(os_gestor_client, db_fake, monkeypatch):
    """Upload genérico (evidências/cancelamento) também grava capturado_em."""
    from tests.test_checklist_os import _FakeS3

    _seed_cenario(db_fake)
    os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]

    fake = _FakeS3()
    monkeypatch.setattr("routers.os.get_s3_client", lambda: fake)
    monkeypatch.setattr("routers.os.bucket", lambda: "bucket-teste")

    resp = os_gestor_client.post(
        f"/api/os/{os_id}/fotos",
        files={"arquivo": ("foto.jpg", b"\xff\xd8\xff\xe0 fake jpeg", "image/jpeg")},
        data={"capturado_em": "2026-05-10T08:15:30-03:00"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["capturado_em"] == "2026-05-10T08:15:30-03:00"
    assert db_fake._dados["os_fotos"][-1]["capturado_em"] == "2026-05-10T08:15:30-03:00"


def test_snapshot_respeita_o_tipo_da_os(os_gestor_client, db_fake):
    """Modelos específicos de um contrato não entram na O.S de outro tipo."""
    _seed_cenario(db_fake)
    db_fake._dados["os_checklist_modelos"].extend(
        [
            {"id": 500, "tipo": "geral", "grupo": 1, "ordem": 1, "classificacao": "1.1",
             "pergunta": "Geral?", "exige_foto": False, "ativo": True},
            {"id": 501, "tipo": "linha_viva", "grupo": 2, "ordem": 1, "classificacao": "2.1",
             "pergunta": "Específico de linha viva?", "exige_foto": False, "ativo": True},
        ]
    )
    os_id = _criar_os(os_gestor_client, tipo="construcao").json()["id"]
    itens = [i for i in db_fake._dados["os_checklist_itens"] if i["os_id"] == os_id]
    assert {i["classificacao"] for i in itens} == {"1.1"}
    assert all(i["pergunta"] == "Geral?" for i in itens)

def test_relatorio_os_layout_sem_historico_e_mao_de_obra(os_gestor_client, db_fake):
    """Relatório de execução: sem LINHA DO TEMPO e sem MÃO DE OBRA; unidade do
    contrato (construção = USC) no título e na coluna de fator."""
    import pymupdf

    _seed_cenario(db_fake)
    os_id = _criar_os_aberta_em_andamento(os_gestor_client)
    resp = os_gestor_client.get(f"/api/os/{os_id}/pdf")
    assert resp.status_code == 200, resp.text

    doc = pymupdf.open(stream=resp.content, filetype="pdf")
    texto = "\n".join(page.get_text() for page in doc)
    assert "APLICADOS (USC)" in texto
    assert "USC unit." in texto
    assert "Total aplicado: 0" in texto
    assert "ULV" not in texto
    assert "LINHA DO TEMPO" not in texto
    assert "HIST" not in texto  # HISTÓRICO DE STATUS
    assert "M.O." not in texto  # seção de MÃO DE OBRA removida
    assert "Evidências fotográficas" not in texto  # contagem de fotos removida


def test_relatorio_os_inclui_logo_e_dados_da_empresa(os_gestor_client, db_fake):
    """Cabeçalho do relatório de O.S leva a logo e os dados da empresa."""
    import pymupdf

    _seed_cenario(db_fake)
    os_id = _criar_os(os_gestor_client).json()["id"]
    resp = os_gestor_client.get(f"/api/os/{os_id}/pdf")
    assert resp.status_code == 200, resp.text

    doc = pymupdf.open(stream=resp.content, filetype="pdf")
    texto = "\n".join(page.get_text() for page in doc)
    assert "MUNARETTO ELETRIFICAÇÕES LTDA" in texto
    assert "27.662.805/0001-57" in texto
    assert any(page.get_images(full=True) for page in doc)


def test_relatorio_os_unidade_ulv_para_linha_viva(os_gestor_client, db_fake):
    """Relatório de O.S do tipo linha viva usa a unidade ULV (não USC)."""
    import pymupdf

    _seed_cenario(db_fake)
    os_id = _criar_os(os_gestor_client, tipo="linha_viva").json()["id"]
    resp = os_gestor_client.get(f"/api/os/{os_id}/pdf")
    assert resp.status_code == 200, resp.text

    doc = pymupdf.open(stream=resp.content, filetype="pdf")
    texto = "\n".join(page.get_text() for page in doc)
    assert "APLICADOS (ULV)" in texto
    assert "ULV unit." in texto
    assert "USC" not in texto

def test_relatorio_os_descricao_longa_com_quebra(os_gestor_client, db_fake):
    """Descrição longa de serviço não é truncada: quebra automática na coluna
    Produto mantém o texto completo dentro da célula."""
    import pymupdf

    _seed_cenario(db_fake)
    nome_longo = (
        "Serviço de terraplenagem com caçamba sobre caminhão para transporte de "
        "material excedente até o bota-fora autorizado pelo fiscal da obra central"
    )
    db_fake._dados["produtos"].append(
        {"id": 8, "codigo": "TERRA-01", "nome": nome_longo, "unidade": "UN",
         "preco_unitario": 6.66, "ativo": True, "tipo": "construcao"}
    )
    os_id = _criar_os(os_gestor_client).json()["id"]
    assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
    resp = os_gestor_client.post(
        f"/api/os/{os_id}/materiais",
        json={"produto_id": 8, "quantidade_usada": 2, "tipo_usc": "normal"},
    )
    assert resp.status_code == 201, resp.text

    pdf = os_gestor_client.get(f"/api/os/{os_id}/pdf")
    assert pdf.status_code == 200, pdf.text
    doc = pymupdf.open(stream=pdf.content, filetype="pdf")
    texto = " ".join(page.get_text() for page in doc)
    import re as _re

    texto = _re.sub(r"\s+", " ", texto)
    # Trechos do MEIO e do FIM da descrição aparecem (nada truncado em 60 chars;
    # quebras de linha da coluna são normalizadas antes da checagem).
    assert "caçamba sobre caminhão" in texto
    assert "bota-fora autorizado" in texto
    assert "fiscal da obra central" in texto
    assert "Total aplicado: 13.32" in texto  # 2 x 6.66, sem sufixo na linha


class TestCorrecoesLote1:
    """Regressões do lote de correções críticas (data_abertura real, fotos em
    O.S encerradas e bloqueios de auditoria)."""

    def test_data_abertura_gravada_na_transicao_para_aberta(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]

        # Rascunho criado: a abertura só passa a valer quando a O.S abre.
        rascunho = os_gestor_client.get(f"/api/os/{os_id}").json()
        assert not rascunho.get("data_abertura")

        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        aberta = os_gestor_client.get(f"/api/os/{os_id}").json()
        assert aberta.get("data_abertura"), "data_abertura deve ser gravada ao abrir a O.S"

    def test_foto_negada_em_os_cancelada(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        assert (
            os_gestor_client.put(
                f"/api/os/{os_id}/status",
                json={"novo_status": "cancelada", "justificativa": "Cliente desistiu do serviço nesta obra."},
            ).status_code
            == 200
        )

        resp = os_gestor_client.post(
            f"/api/os/{os_id}/fotos",
            files={"arquivo": ("evidencia.jpg", b"\xff\xd8\xff\xe0conteudo", "image/jpeg")},
        )
        assert resp.status_code == 409, resp.text
        assert db_fake._dados["os_fotos"] == []

    def test_foto_negada_em_os_concluida(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        # Movimenta até concluída pelo caminho da máquina (sem gates extras).
        for novo in ("aberta", "em_andamento", "concluida"):
            r = os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": novo})
            assert r.status_code == 200, r.text

        resp = os_gestor_client.post(
            f"/api/os/{os_id}/fotos",
            files={"arquivo": ("evidencia.jpg", b"\xff\xd8\xff\xe0conteudo", "image/jpeg")},
        )
        assert resp.status_code == 409, resp.text


class _S3Presigned:
    """Stub do S3 para testes de listagem/download (presigned + get + delete)."""

    def delete_object(self, **kwargs):
        return {}

    def generate_presigned_url(self, *args, **kwargs):
        return "https://presigned.teste/url"

    def get_object(self, Bucket=None, Key=None):
        class _Corpo:
            def read(self):
                return b"conteudo-da-foto"

        return {"Body": _Corpo()}


def test_baixar_arquivo_foto_proxy(os_gestor_client, db_fake, monkeypatch):
    """Proxy autenticado da evidência (Modo Campo cacheia as fotos offline)."""
    _seed_cenario(db_fake)
    monkeypatch.setattr("routers.os.get_s3_client", lambda: _S3Presigned())
    monkeypatch.setattr("routers.os.bucket", lambda: "bucket-teste")
    os_id = _criar_os(os_gestor_client).json()["id"]
    db_fake._dados["os_fotos"].append(
        {
            "id": 77,
            "os_id": os_id,
            "nome_original": "evidencia.jpg",
            "tamanho_bytes": 10,
            "mime_type": "image/jpeg",
            "bucket_key": "os_fotos/x.jpg",
        }
    )

    resp = os_gestor_client.get(f"/api/os/{os_id}/fotos/77/arquivo")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("image/jpeg")
    assert resp.content == b"conteudo-da-foto"

    # Foto de outra O.S / inexistente não vaza.
    assert os_gestor_client.get(f"/api/os/{os_id}/fotos/999/arquivo").status_code == 404


def test_upload_foto_com_magia_invalida_400(os_gestor_client, db_fake):
    """Magic bytes não conferem com o content_type declarado -> recusa 400."""
    _seed_cenario(db_fake)
    os_id = _criar_os(os_gestor_client).json()["id"]
    resp = os_gestor_client.post(
        f"/api/os/{os_id}/fotos",
        files={"arquivo": ("falsa.jpg", b"conteudo que nao e jpeg", "image/jpeg")},
    )
    assert resp.status_code == 400
    assert "não corresponde" in resp.json()["detail"]


def test_listar_fotos_campo_sem_dados_internos(os_gestor_client, os_campo_client, db_fake, monkeypatch):
    """Usuário de campo não recebe bucket_key/enviado_por (exposição mínima)."""
    _seed_cenario(db_fake)
    monkeypatch.setattr("routers.os.get_s3_client", lambda: _S3Presigned())
    monkeypatch.setattr("routers.os.bucket", lambda: "bucket-teste")
    os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
    assert os_campo_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
    db_fake._dados["os_fotos"].append(
        {
            "id": 1,
            "os_id": os_id,
            "nome_original": "evidencia.jpg",
            "tamanho_bytes": 100,
            "mime_type": "image/jpeg",
            "bucket_key": "os_fotos/1/abc.jpg",
            "enviado_por": "gestor@munaretto.com",
            "created_at": "2026-01-01T00:00:00Z",
        }
    )

    lista_campo = os_campo_client.get(f"/api/os/{os_id}/fotos").json()
    assert len(lista_campo) == 1
    assert "bucket_key" not in lista_campo[0]
    assert "enviado_por" not in lista_campo[0]
    assert lista_campo[0]["url_temporaria"].startswith("https://")

    lista_gestor = os_gestor_client.get(f"/api/os/{os_id}/fotos").json()
    assert "bucket_key" in lista_gestor[0]
    assert "enviado_por" in lista_gestor[0]


def test_respostas_com_headers_de_seguranca(client):
    """Middlewares de segurança adicionam os cabeçalhos mínimos."""
    resp = client.get("/health")
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("referrer-policy") == "same-origin"


class TestCorrecoesLote3:
    """Regressões do Lote 3 (lógica de negócio)."""

    def test_troca_de_tipo_bloqueada_apos_lancamento(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        lance = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 2})
        assert lance.status_code == 201
        resp = os_gestor_client.put(f"/api/os/{os_id}", json={"tipo": "manutencao"})
        assert resp.status_code == 409
        assert "tipo/contrato" in resp.json()["detail"]

        # Sem histórico (rascunho recém-criado) a troca continua permitida.
        os2 = _criar_os(os_gestor_client).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os2}", json={"tipo": "linha_viva"}).status_code == 200

    def test_edicao_parcial_nao_dispara_trava_de_tipo(self, os_gestor_client, db_fake):
        """PUT parcial sem o campo tipo (default do modelo) continua editando."""
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, tipo="manutencao").json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        lance = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 1})
        assert lance.status_code == 201
        resp = os_gestor_client.put(f"/api/os/{os_id}", json={"descricao_escopo": "Só o escopo mudou."})
        assert resp.status_code == 200, resp.text

    def test_lancamento_zerado_pelo_arredondamento_400(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        db_fake._dados["produtos"].append(
            {
                "id": 9,
                "codigo": "TINY-01",
                "nome": "Serviço mínimo",
                "unidade": "UN",
                "preco_unitario": 0.0001,
                "ativo": True,
                "tipo": "construcao",
            }
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200

        resp = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 9, "quantidade_usada": 0.001})
        assert resp.status_code == 400
        assert "zero" in resp.json()["detail"]

    def test_snapshot_com_classificacao_duplicada_nao_quebra(self, os_gestor_client, db_fake):
        """Catálogo com a MESMA classificação em 'geral' e no tipo da O.S gera
        UMA linha (vale o modelo específico), sem falhar o snapshot."""
        _seed_cenario(db_fake)
        db_fake._dados["os_checklist_modelos"].extend(
            [
                {"id": 1, "tipo": "geral", "grupo": 1, "ordem": 1, "classificacao": "1.1",
                 "pergunta": "Geral: conferiu o projeto?", "exige_foto": False, "ativo": True},
                {"id": 2, "tipo": "construcao", "grupo": 1, "ordem": 1, "classificacao": "1.1",
                 "pergunta": "Construção: conferiu o projeto?", "exige_foto": False, "ativo": True},
            ]
        )
        os_id = _criar_os(os_gestor_client).json()["id"]
        itens = [i for i in db_fake._dados["os_checklist_itens"] if i["os_id"] == os_id]
        assert len(itens) == 1
        assert itens[0]["classificacao"] == "1.1"
        assert itens[0]["pergunta"] == "Construção: conferiu o projeto?"


class _S3Contador:
    """Registra as chaves apagadas do bucket (delete_object)."""

    def __init__(self):
        self.apagadas = []

    def delete_object(self, **kwargs):
        self.apagadas.append(kwargs["Key"])
        return {}


class TestCorrecoesLote5:
    """Lacunas de cobertura do Lote 5."""

    def test_estorno_de_material_ok_404_e_campo_em_execucao(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        lanc = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 2}).json()
        lid = lanc["id"]

        resp = os_gestor_client.delete(f"/api/os/{os_id}/materiais/{lid}")
        assert resp.status_code == 200, resp.text
        assert all(m["os_id"] != os_id for m in db_fake._dados["os_materiais"])

        assert os_gestor_client.delete(f"/api/os/{os_id}/materiais/{lid}").status_code == 404

        # Campo estorna em O.S em execução (correção de lançamento errado).
        os2 = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        assert os_campo_client.put(f"/api/os/{os2}/status", json={"novo_status": "aberta"}).status_code == 200
        lanc2 = os_campo_client.post(f"/api/os/{os2}/materiais", json={"produto_id": 7, "quantidade_usada": 1}).json()
        resp = os_campo_client.delete(f"/api/os/{os2}/materiais/{lanc2['id']}")
        assert resp.status_code == 200, resp.text
        assert all(m["os_id"] != os2 for m in db_fake._dados["os_materiais"])

    def test_estorno_campo_bloqueado_em_os_encerrada(self, os_gestor_client, os_campo_client, db_fake):
        """Ajuste pós-conclusão continua sendo do gestor."""
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        for novo in ("aberta", "em_andamento", "concluida"):
            assert os_campo_client.put(f"/api/os/{os_id}/status", json={"novo_status": novo}).status_code == 200
        lanc = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 2}).json()

        resp = os_campo_client.delete(f"/api/os/{os_id}/materiais/{lanc['id']}")
        assert resp.status_code == 400
        assert "gestor" in resp.json()["detail"]

        # Gestor segue estornando em encerrada.
        resp_g = os_gestor_client.delete(f"/api/os/{os_id}/materiais/{lanc['id']}")
        assert resp_g.status_code == 200, resp_g.text

    def test_estorno_campo_fora_da_equipe_403(self, os_gestor_client, os_campo_client, db_fake):
        _seed_cenario(db_fake)
        # O.S da equipe 200 (o campo atua na equipe 100).
        os_id = _criar_os(os_gestor_client, equipe_id=200).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        lanc = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 2}).json()
        resp = os_campo_client.delete(f"/api/os/{os_id}/materiais/{lanc['id']}")
        assert resp.status_code == 403

    def test_excluir_foto_gestor_remove_linha_e_objeto(self, os_gestor_client, db_fake, monkeypatch):
        _seed_cenario(db_fake)
        s3 = _S3Contador()
        monkeypatch.setattr("routers.os.get_s3_client", lambda: s3)
        monkeypatch.setattr("routers.os.bucket", lambda: "bucket-teste")
        os_id = _criar_os(os_gestor_client).json()["id"]
        _anexar_foto_via_banco(db_fake, os_id, qtd=1)
        foto_id = db_fake._dados["os_fotos"][0]["id"]
        chave = db_fake._dados["os_fotos"][0]["bucket_key"]

        resp = os_gestor_client.delete(f"/api/os/{os_id}/fotos/{foto_id}")
        assert resp.status_code == 200, resp.text
        assert db_fake._dados["os_fotos"] == []
        assert s3.apagadas == [chave]

    def test_excluir_os_com_filhos_remove_objetos_do_bucket(self, os_gestor_client, db_fake, monkeypatch):
        _seed_cenario(db_fake)
        s3 = _S3Contador()
        monkeypatch.setattr("routers.os.get_s3_client", lambda: s3)
        monkeypatch.setattr("routers.os.bucket", lambda: "bucket-teste")
        os_id = _criar_os(os_gestor_client).json()["id"]
        for novo in ("aberta", "em_andamento", "concluida"):
            assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": novo}).status_code == 200
        os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 2})
        _anexar_foto_via_banco(db_fake, os_id, qtd=2)

        chaves = [f["bucket_key"] for f in db_fake._dados["os_fotos"] if f["os_id"] == os_id]
        resp = os_gestor_client.delete(f"/api/os/{os_id}")
        assert resp.status_code == 200, resp.text
        assert all(o["id"] != os_id for o in db_fake._dados["ordens_servico"])
        assert sorted(s3.apagadas) == sorted(chaves)

    def test_matriz_de_transicoes_invalidas_422(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        # Cada par (atual -> destino) fora da máquina de estados deve devolver
        # 422 ANTES de qualquer gate de checklist/justificativa.
        casos = [
            ("aberta", "rascunho"),
            ("em_andamento", "aberta"),
            ("concluida", "cancelada"),
            ("concluida", "cancelada"),
            ("cancelada", "concluida"),
            ("rascunho", "concluida"),
        ]
        for status_atual, destino in casos:
            os_id = _criar_os(os_gestor_client).json()["id"]
            db_fake._dados["ordens_servico"][-1]["status"] = status_atual
            resp = os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": destino})
            assert resp.status_code == 422, (status_atual, destino, resp.text)
            assert "Transição inválida" in resp.json()["detail"]

    def test_upload_foto_mime_nao_permitido_400(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        resp = os_gestor_client.post(
            f"/api/os/{os_id}/fotos",
            files={"arquivo": ("nota.txt", b"apenas texto", "text/plain")},
        )
        assert resp.status_code == 400
        assert db_fake._dados["os_fotos"] == []


class TestOsRetroativa:
    """O.S retroativa: serviço já executado em papel — nasce em andamento,
    sem checklist, na data real da execução."""

    JUSTIFICATIVA = "Emergência de fim de semana registrada no formulário de papel."

    def _seed_com_modelo_checklist(self, db_fake):
        """Cenário com catálogo de checklist ativo (prova que o snapshot não roda)."""
        _seed_cenario(db_fake)
        db_fake._dados["os_checklist_modelos"].append(
            {
                "id": 1,
                "tipo": "geral",
                "grupo": 1,
                "ordem": 1,
                "classificacao": "1.1",
                "pergunta": "EPIs conferidos?",
                "exige_foto": False,
                "ativo": True,
            }
        )

    def _criar_retroativa(self, client, **overrides):
        payload = {
            "obra_id": 5,
            "equipe_id": 100,
            "retroativa": True,
            "data_execucao": "2026-09-10",
            "justificativa_retroativa": self.JUSTIFICATIVA,
            **overrides,
        }
        return client.post("/api/os/", json=payload)

    def test_criar_retroativa_nasce_em_andamento_sem_checklist(self, os_gestor_client, db_fake):
        self._seed_com_modelo_checklist(db_fake)
        resp = self._criar_retroativa(os_gestor_client)
        assert resp.status_code == 201, resp.text
        dados = resp.json()
        assert dados["status"] == "em_andamento"
        assert dados["retroativa"] is True
        assert dados["checklist_dispensado"] is True
        assert dados["data_execucao"] == "2026-09-10"
        # Nada de snapshot: o catálogo tinha item ativo, mas a O.S é dispensada.
        assert [i for i in db_fake._dados["os_checklist_itens"] if i["os_id"] == dados["id"]] == []
        historico = [h for h in db_fake._dados["os_historico"] if h["os_id"] == dados["id"]]
        assert historico and historico[-1]["status_novo"] == "em_andamento"
        assert "retroativa" in historico[-1]["justificativa"].lower()

    def test_leituras_nao_recriam_checklist(self, os_gestor_client, db_fake):
        """garantir_snapshot não pode ressuscitar os itens em GETs."""
        self._seed_com_modelo_checklist(db_fake)
        os_id = self._criar_retroativa(os_gestor_client).json()["id"]

        assert os_gestor_client.get(f"/api/os/{os_id}").status_code == 200
        assert os_gestor_client.get(f"/api/os/{os_id}/checklist").status_code == 200

        itens = [i for i in db_fake._dados["os_checklist_itens"] if i["os_id"] == os_id]
        assert itens == []
        # O gate de conclusão libera (sem itens).
        detalhe = os_gestor_client.get(f"/api/os/{os_id}").json()
        assert detalhe["checklist"]["completo"] is True
        assert detalhe["checklist"]["inicio_liberado"] is True

    def test_lancar_material_e_concluir_com_data_da_execucao(self, os_gestor_client, db_fake):
        self._seed_com_modelo_checklist(db_fake)
        os_id = self._criar_retroativa(os_gestor_client).json()["id"]

        resp = os_gestor_client.post(
            f"/api/os/{os_id}/materiais",
            json={"produto_id": 7, "quantidade_usada": 2, "tipo_usc": "normal"},
        )
        assert resp.status_code in (200, 201), resp.text

        concluiu = os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "concluida"})
        assert concluiu.status_code == 200, concluiu.text
        linha = next(o for o in db_fake._dados["ordens_servico"] if o["id"] == os_id)
        assert str(linha["data_fim"]).startswith("2026-09-10")
        # Gestor ainda pode complementar lançamentos na O.S encerrada.
        extra = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 1})
        assert extra.status_code in (200, 201)

    def test_retroativa_exige_justificativa_e_data(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        sem_justificativa = self._criar_retroativa(os_gestor_client, justificativa_retroativa="")
        assert sem_justificativa.status_code == 422

        justificativa_curta = self._criar_retroativa(os_gestor_client, justificativa_retroativa="curta")
        assert justificativa_curta.status_code == 422

        sem_data = self._criar_retroativa(os_gestor_client, data_execucao=None)
        assert sem_data.status_code == 400

        data_futura = self._criar_retroativa(os_gestor_client, data_execucao="2999-01-01")
        assert data_futura.status_code == 400

    def test_os_normal_continua_gerando_checklist(self, os_gestor_client, db_fake):
        """Regressão: sem a flag, o snapshot segue acontecendo."""
        self._seed_com_modelo_checklist(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        itens = [i for i in db_fake._dados["os_checklist_itens"] if i["os_id"] == os_id]
        assert len(itens) == 1

    def test_campo_nao_pode_criar_retroativa(self, os_campo_client, db_fake):
        self._seed_com_modelo_checklist(db_fake)
        resp = self._criar_retroativa(os_campo_client)
        assert resp.status_code == 403

    def test_impressao_modelo_usa_data_da_execucao(self, os_gestor_client, db_fake):
        """O modelo impresso da retroativa mostra a data real da execução
        (a O.S retroativa não preenche prazo_entrega)."""
        import pymupdf

        self._seed_com_modelo_checklist(db_fake)
        os_id = self._criar_retroativa(os_gestor_client).json()["id"]

        resp = os_gestor_client.get(f"/api/os/{os_id}/imprimir")
        assert resp.status_code == 200, resp.text
        doc = pymupdf.open(stream=resp.content, filetype="pdf")
        texto = "\n".join(pagina.get_text() for pagina in doc)
        assert "10/09/2026" in texto

    def test_campo_nao_recebe_retroativa_na_listagem(self, os_gestor_client, os_campo_client, db_fake):
        """A retroativa não entra no pacote/quadro do campo; a normal entra."""
        self._seed_com_modelo_checklist(db_fake)
        retro_id = self._criar_retroativa(os_gestor_client, equipe_id=100).json()["id"]

        normal_id = _criar_os(os_gestor_client, equipe_id=100).json()["id"]
        assert os_gestor_client.put(f"/api/os/{normal_id}/status", json={"novo_status": "aberta"}).status_code == 200

        ids_campo = {o["id"] for o in os_campo_client.get("/api/os/").json()}
        assert normal_id in ids_campo
        assert retro_id not in ids_campo

        ids_gestor = {o["id"] for o in os_gestor_client.get("/api/os/").json()}
        assert retro_id in ids_gestor

    def test_campo_nao_acessa_nem_opera_retroativa(self, os_gestor_client, os_campo_client, db_fake):
        """Mesmo com a equipe vinculada, o campo não abre nem opera a retroativa."""
        self._seed_com_modelo_checklist(db_fake)
        os_id = self._criar_retroativa(os_gestor_client, equipe_id=100).json()["id"]

        assert os_campo_client.get(f"/api/os/{os_id}").status_code == 403
        assert os_campo_client.get(f"/api/os/{os_id}/checklist").status_code == 403
        assert os_campo_client.put(f"/api/os/{os_id}/status", json={"novo_status": "concluida"}).status_code == 403
        materiais = os_campo_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 1})
        assert materiais.status_code == 403


class TestListagemContadores:
    """Contadores dos cards da listagem (RPC os_contadores no banco)."""

    def test_listar_os_traz_materiais_aplicados_e_fotos(self, os_gestor_client, db_fake):
        _seed_cenario(db_fake)
        os_id = _criar_os(os_gestor_client).json()["id"]
        assert os_gestor_client.put(f"/api/os/{os_id}/status", json={"novo_status": "aberta"}).status_code == 200
        # Qtd USC normal = 40 (cadastro) -> 4 x 40 = 160 aplicado.
        resp = os_gestor_client.post(f"/api/os/{os_id}/materiais", json={"produto_id": 7, "quantidade_usada": 4})
        assert resp.status_code == 201, resp.text
        _anexar_foto_via_banco(db_fake, os_id, qtd=2)

        listagem = os_gestor_client.get("/api/os/?limit=10")
        assert listagem.status_code == 200, listagem.text
        linha = next(o for o in listagem.json() if o["id"] == os_id)
        assert linha["total_materiais_aplicado"] == 160.0
        assert linha["fotos_count"] == 2

    def test_listar_os_resumo_mantem_campos_da_listagem(self, os_gestor_client, db_fake):
        """`resumo=true` (pacote de campo) preserva busca/cards e contadores."""
        _seed_cenario(db_fake)
        os_id = _criar_os(
            os_gestor_client,
            descricao_escopo="Troca de poste na rua A",
            chave="CH-334",
        ).json()["id"]
        _anexar_foto_via_banco(db_fake, os_id, qtd=1)

        resp = os_gestor_client.get("/api/os/?limit=10&resumo=true")
        assert resp.status_code == 200, resp.text
        linha = next(o for o in resp.json() if o["id"] == os_id)
        assert linha["descricao_escopo"] == "Troca de poste na rua A"
        assert linha["chave"] == "CH-334"
        assert linha["fotos_count"] == 1
