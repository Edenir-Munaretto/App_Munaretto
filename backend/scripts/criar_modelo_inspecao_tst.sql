-- Modelo "Inspeção de Segurança do Trabalho - Construção e Manutenção".
--
-- Idempotente: pode ser executado mais de uma vez sem erro.
-- Aplicar no SQL Editor do Supabase. É apenas cadastro: não exige deploy de
-- backend/frontend. A última página do modelo original está em branco e é
-- ignorada (o PDF do sistema não gera página de orientações para este modelo).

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
           AND nome = 'Inspeção de Segurança do Trabalho - Construção e Manutenção'
         LIMIT 1;
    END IF;

    IF v_atividade_id IS NOT NULL AND v_modelo_id IS NULL THEN
    INSERT INTO inspecao_modelos
        (atividade_id, nome, descricao, tipo_resposta, tipo_servico, ativo)
    VALUES
        (v_atividade_id,
         'Inspeção de Segurança do Trabalho - Construção e Manutenção',
         'Checklist do SESMT para inspeção de segurança do trabalho em construção e manutenção.',
         'sim_nao_na',
         'Construção e Manutenção',
         TRUE)
    RETURNING id INTO v_modelo_id;

    -- 1) PLANEJAMENTO / EXECUÇÃO
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 1, 'PLANEJAMENTO / EXECUÇÃO') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '1.1', 'Foi realizado corretamente a APR / planejamento da atividade?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '1.2', 'Os empregados são habilitados/capacitados/treinados e autorizados para execução das tarefas?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '1.3', 'O supervisor da tarefa (Guardião da Vida) está atento a execução das tarefas?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 4, '1.4', 'Foi realizado análise da estrutura e testes do poste', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 5, '1.5', 'Foi percorrido a rede antes de energizar?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 6, '1.6', 'Atividade encontra-se sob o controle do COD com autorização através de documento?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 7, '1.7', 'Os empregados estão sem adornos?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 8, '1.8', 'A equipe está com a quantidade suficiente de pessoas para execução dos serviços?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 9, '1.9', 'A equipe possui recurso para comunicação? (Rádio, Celular, Tablet)', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 10, '1.10', 'Outras situações de riscos encontradas?', FALSE, TRUE);

    -- 2) SINALIZAÇÃO / DELIMITAÇÃO
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 2, 'SINALIZAÇÃO / DELIMITAÇÃO') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '2.1', 'Realizado o bloqueio e o impedimento dos equipamentos/rede?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '2.2', 'A placa de sinalização de impedimento de operação foi instalada conforme procedimento?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '2.3', 'A área de trabalho e o veículo encontra-se devidamente delimitada e sinalizada?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 4, '2.4', 'Outras situações de riscos encontradas?', FALSE, TRUE);

    -- 3) TESTE / ATERRAMENTO
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 3, 'TESTE / ATERRAMENTO') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '3.1', 'Foi realizado a constatação da ausência de tensão?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '3.2', 'Instalado o aterramento temporário conforme procedimento?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '3.3', 'Foi realizado o teste de funcionamento dos equipamentos para constatação de ausência de tensão?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 4, '3.4', 'Foi sinalizado local de aterramento', FALSE, TRUE);

    -- 4) EQUIPAMENTO DE PROTEÇÃO INDIVIDUAL
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 4, 'EQUIPAMENTO DE PROTEÇÃO INDIVIDUAL') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '4.1', 'Todos possuem e estão utilizando cinto de segurança, trava quedas e talabarte, conforme padrão?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '4.2', 'Cinto de segurança está dentro do prazo de validade?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '4.3', 'Possuem e estão utilizando luvas isolantes de acordo com a classe de tensão e com ensaio de elétrica dentro do prazo de validade?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 4, '4.4', 'Vestimenta FR padronizada, em perfeito estado de conservação?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 5, '4.5', 'Todos possuem e estão utilizando óculos de segurança?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 6, '4.6', 'Todos possuem e estão utilizando o capacete de segurança com jugular devidamente ajustada?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 7, '4.7', 'O ensaio elétrico de capacete está dentro do prazo de validade?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 8, '4.8', 'Possuem e estão utilizando os EPI específicos para motosserra?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 9, '4.9', 'Todos possuem e estão utilizando calçado de segurança em boas condições de uso conforme padrão?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 10, '4.10', 'Possuem e estão utilizando luvas de serviços gerais em boas condições de uso?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 11, '4.11', 'Demais EPI´s necessários para a tarefa estão em boas condições de uso?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 12, '4.12', 'Os EPI´s estão devidamente acondicionados, separados de materiais e ferramentas?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 13, '4.13', 'Todos possuem e estão utilizando capa de chuva em boas condições de uso.', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 14, '4.14', 'Os mosquetões estão em boas condições?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 15, '4.15', 'Outras situações de risco encontradas?', FALSE, TRUE);

    -- 5) ESCADAS
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 5, 'ESCADAS') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '5.1', 'Posicionamento, amarração e encontra-se travada conforme procedimento?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '5.2', 'Transportada, manuseada e utilizada conforme procedimento?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '5.3', 'Degraus, montantes, travas, cordas, carretilhas em boas condições de uso (inspeção visual)?', FALSE, TRUE);

    -- 6) VEICULO
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 6, 'VEICULO') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '6.1', 'As sapatas estão acionadas, corretamente posicionadas e calçadas conforme procedimento?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '6.2', 'Calçados pneus corretamente conforme procedimento?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '6.3', 'Outras situações de risco encontradas?', FALSE, TRUE);

    -- 7) EQUIPAMENTOS E FERRAMENTAS
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 7, 'EQUIPAMENTOS E FERRAMENTAS') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '7.1', 'A linha da vida está em boas condições uso e está ancorada conforme procedimento?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '7.2', 'Existem e em condições de uso, todos equipamentos/ferramentas necessários à execução da tarefa?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '7.3', 'Os equipamentos/ferramentas estão limpos, conservados e devidamente acondicionados?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 4, '7.4', 'Outras situações de risco encontradas?', FALSE, TRUE);
    END IF;
END $$;
