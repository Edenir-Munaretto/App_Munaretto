-- Modelo "Inspeção de Segurança - Disco de Tacógrafo" com página de orientações.
--
-- Idempotente: pode ser executado mais de uma vez sem erro.
-- Aplicar no SQL Editor do Supabase ANTES do deploy do backend.
--
-- 1) Adiciona as colunas `instrucoes`, `orientacoes_pdf` e `assinatura_cargo`
--    nos modelos e nas inspeções (snapshot).
-- 2) Cria o modelo com o checklist Sim/Não/N/A e a página exata de orientações.
--    Se o modelo já existir, preenche `orientacoes_pdf` e `assinatura_cargo`
--    quando estiverem vazios.
-- 3) `assinatura_cargo = 'motorista'`: no PDF assina somente o membro da
--    equipe/funcionário cujo cargo contém "motorista".

ALTER TABLE IF EXISTS inspecao_modelos
    ADD COLUMN IF NOT EXISTS instrucoes TEXT;

ALTER TABLE IF EXISTS inspecao_modelos
    ADD COLUMN IF NOT EXISTS orientacoes_pdf VARCHAR(120);

ALTER TABLE IF EXISTS inspecao_modelos
    ADD COLUMN IF NOT EXISTS assinatura_cargo VARCHAR(120);

ALTER TABLE IF EXISTS inspecoes
    ADD COLUMN IF NOT EXISTS instrucoes TEXT;

ALTER TABLE IF EXISTS inspecoes
    ADD COLUMN IF NOT EXISTS orientacoes_pdf VARCHAR(120);

ALTER TABLE IF EXISTS inspecoes
    ADD COLUMN IF NOT EXISTS assinatura_cargo VARCHAR(120);

DO $$
DECLARE
    v_atividade_id INTEGER;
    v_modelo_id INTEGER;
    v_grupo_id INTEGER;
BEGIN
    SELECT id INTO v_atividade_id FROM inspecao_atividades WHERE nome = 'Segurança';
    IF v_atividade_id IS NOT NULL THEN
        SELECT id INTO v_modelo_id
          FROM inspecao_modelos
         WHERE atividade_id = v_atividade_id
           AND nome = 'Inspeção de Segurança - Disco de Tacógrafo'
         LIMIT 1;
    END IF;

    IF v_modelo_id IS NOT NULL THEN
        UPDATE inspecao_modelos
           SET orientacoes_pdf = 'tacografo_disco'
         WHERE id = v_modelo_id
           AND (orientacoes_pdf IS NULL OR orientacoes_pdf = '');
        -- No Disco de Tacógrafo assina somente o motorista (cargo com "motorista").
        UPDATE inspecao_modelos
           SET assinatura_cargo = 'motorista'
         WHERE id = v_modelo_id
           AND (assinatura_cargo IS NULL OR assinatura_cargo = '');
    END IF;

    IF v_atividade_id IS NOT NULL AND v_modelo_id IS NULL THEN
    INSERT INTO inspecao_modelos
        (atividade_id, nome, descricao, tipo_resposta, tipo_servico, instrucoes, orientacoes_pdf, assinatura_cargo, ativo)
    VALUES
        (v_atividade_id,
         'Inspeção de Segurança - Disco de Tacógrafo',
         'Checklist do SESMT para inspeção de segurança do disco de tacógrafo.',
         'sim_nao_na',
         NULL,
         'Tacógrafo

- O aparelho registra, de forma inalterável, a velocidade desenvolvida, distância percorrida e tempo de movimento e parada do veículo, entre outros.
- Nele, ficam registradas importantes informações, que são aceitas legalmente como prova em caso de acidente. Uma vez gravados os dados não podem ser alterados e caso haja a tentativa de burlar é facilmente identificado.
- Manter com fita de impressão alimentada, no caso dos digitais.
- O tacógrafo é um equipamento importante para o controle e a segurança da operação. Sua conservação e funcionamento adequado são responsabilidades que contribuem para a prevenção de acidentes e o cumprimento da legislação de trânsito.',
         'tacografo_disco',
         'motorista',
         TRUE)
    RETURNING id INTO v_modelo_id;

    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 1, 'Tacógrafos') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '1.1', 'O aparelho de Tacógrafo está com a aferição do INMETRO em dia;', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '1.2', 'Fita de impressão alimentada, no caso dos digitais;', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '1.3', 'Fita de impressão reserva;', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 4, '1.4', 'Houve ultrapassagem da velocidade permitida constatada nos discos;', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 5, '1.5', 'O equipamento está registrando corretamente as informações de velocidade, distância e tempo.', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 6, '1.6', 'Há mensagens de erro, falhas ou alertas no equipamento.', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 7, '1.7', 'O motorista ficou ciente de que infringiu o limite de velocidade;', FALSE, TRUE);
    END IF;
END $$;
