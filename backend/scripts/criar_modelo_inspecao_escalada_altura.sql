-- Modelo "Inspeção de Segurança do Sistema de Escalada em Altura".
--
-- Idempotente: pode ser executado mais de uma vez sem erro.
-- Aplicar no SQL Editor do Supabase ANTES do deploy do backend.
--
-- 1) Garante as colunas `instrucoes` e `orientacoes_pdf` nos modelos e nas
--    inspeções (snapshot).
-- 2) Cria o modelo com o checklist Sim/Não/N/A e a página exata de orientações.
--    Se o modelo já existir, só preenche `orientacoes_pdf` quando estiver vazio.

ALTER TABLE IF EXISTS inspecao_modelos
    ADD COLUMN IF NOT EXISTS instrucoes TEXT;

ALTER TABLE IF EXISTS inspecao_modelos
    ADD COLUMN IF NOT EXISTS orientacoes_pdf VARCHAR(120);

ALTER TABLE IF EXISTS inspecoes
    ADD COLUMN IF NOT EXISTS instrucoes TEXT;

ALTER TABLE IF EXISTS inspecoes
    ADD COLUMN IF NOT EXISTS orientacoes_pdf VARCHAR(120);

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
           AND nome = 'Inspeção de Segurança do Sistema de Escalada em Altura'
         LIMIT 1;
    END IF;

    IF v_modelo_id IS NOT NULL THEN
        UPDATE inspecao_modelos
           SET orientacoes_pdf = 'escalada_altura'
         WHERE id = v_modelo_id
           AND (orientacoes_pdf IS NULL OR orientacoes_pdf = '');
    END IF;

    IF v_atividade_id IS NOT NULL AND v_modelo_id IS NULL THEN
    INSERT INTO inspecao_modelos
        (atividade_id, nome, descricao, tipo_resposta, tipo_servico, instrucoes, orientacoes_pdf, ativo)
    VALUES
        (v_atividade_id,
         'Inspeção de Segurança do Sistema de Escalada em Altura',
         'Checklist do SESMT para inspeção de segurança do sistema de escalada em altura.',
         'sim_nao_na',
         'Escalada em Altura',
         'Sistema de Escalada em Altura

- Cinto de Segurança: Indicado para deslocamento seguro em altura, posicionamento, prevenção e parada de queda. O cinto de segurança tipo paraquedista pode ser utilizado com um ou mais dos seguintes acessórios: dispositivo trava queda, talabarte de proteção contra queda, aparelhos de subida e descida controlada por corda. Utilizar cinturão adequado à atividade e ao sistema de proteção contra quedas. Ajustar corretamente todas as fitas, fivelas e pontos de conexão. Verificar costuras, fivelas, argolas e possíveis desgastes antes do uso. Conectar os dispositivos somente aos pontos de engate indicados pelo fabricante. Nunca utilizar cinturão danificado ou que tenha sofrido uma queda sem avaliação do fabricante ou pessoa qualificada.

Atenção: O cinturão deve permanecer ajustado ao corpo durante toda a atividade. Não improvisar conexões ou utilizar pontos de engate não previstos.

- Talabarte de posicionamento: Equipamento de segurança destinado a fazer a ancoragem do eletricista, permitindo ajuste de distância na estrutura, com regulador de punho anatômico e mosquetão de engate rápido. Utilizado para proteção contra risco de queda no posicionamento nos trabalhos em altura, sendo utilizado em conjunto com cinturão de segurança tipo paraquedista. Inspecionar o talabarte, regulador, costuras e mosquetões antes de cada utilização. Verificar se o equipamento está corretamente instalado e ajustado à estrutura. Utilizar somente em conjunto com o cinturão compatível. Manter o posicionamento estável, evitando folgas excessivas.

- Fita de Ancoragem: Equipamento de segurança destinado a evitar a queda do trabalhador deve ser utilizada da base do poste, para fazer transposições do trabalhador. Verificar a integridade da fita antes de cada utilização. Conferir se não existem cortes, rasgos, queimaduras ou desgaste. Instalar somente em pontos de ancoragem ou estruturas previamente avaliados e autorizados. Proteger a fita contra arestas cortantes e superfícies que possam danificá-la. Realizar as transposições conforme procedimento definido, garantindo proteção contínua contra quedas.

Atenção: Nunca realizar a transposição ficando desprotegido, mesmo que por poucos segundos.

- Trava quedas: O trava-quedas é um dispositivo de segurança contra quedas para trabalhos em altura executados com deslocamento vertical. Este dispositivo permite que o usuário se prenda a um ponto de ancoragem, através de uma corda, evitando o risco de acidente de queda em altura. Observar o sentido correto de instalação e funcionamento. Testar o mecanismo de travamento conforme orientação do fabricante. Verificar possíveis danos, deformações, corrosão ou travamentos.

- Mosquetão: O mosquetão é um dispositivo de segurança de alta resistência com capacidade para suportar solicitações mecânicas de 22KN no mínimo. Tem a função de prover elos e também funciona como uma polia com atrito. Para contar coma máxima resistência do equipamento, deve-se dar atenção ao uso e a manutenção. A resistência do mosquetão varia com o sentido de tração, sendo mais resistente pelas extremidades do que pelas laterais. Não deve sofrer torções, por isso deve ser instalado corretamente, prevendo-se a forma como será solicitado sobtensão ou dentro de um sistema que deterá uma queda. Verificar o funcionamento da trava e do sistema de fechamento. Manter o mosquetão devidamente fechado e travado durante a utilização. Evitar cargas laterais, torções e esforços fora do eixo de resistência. Não utilizar mosquetões com trincas, deformações ou corrosão.',
         'escalada_altura',
         TRUE)
    RETURNING id INTO v_modelo_id;

    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 1, 'PLANEJAMENTO / EXECUÇÃO') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '1.1', 'O cinto tipo paraquedista possui o número do CA', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '1.2', 'O cinto tipo paraquedista está sendo utilizado dentro da validade do fabricante', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '1.3', 'O tecido, pontos ou costuras do cinto tipo paraquedista (rasgos, cortes, desgastes), está em condições de uso.', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 4, '1.4', 'Os acoplamentos plásticos e/ ou metálicos do cinto tipo paraquedista estão em boas condições', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 5, '1.5', 'O trava queda possui o numero do CA e/ou NBR', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 6, '1.6', 'A integridade física da fita do trava queda está em boas condições', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 7, '1.7', 'O sistema de freio do trava queda está em boas condições de uso', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 8, '1.8', 'O talabarte de Posicionamento possui o número do CA e/ou NBR', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 9, '1.9', 'O cordão do talabarte está em boas condições de uso', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 10, '1.10', 'A capa do talabarte está em condições de uso', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 11, '1.11', 'Os mosquetões possuem rachaduras e corrosões', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 12, '1.12', 'O gatilho dos mosquetões abre e fecha adequadamente', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 13, '1.13', 'A corda linha de vida está em condições de uso', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 14, '1.14', 'As fitas de ancoragem estão em condições de uso', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 15, '1.15', 'A sacola para cinto tipo paraquedista está em condições de uso', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 16, '1.16', 'Durante a inspeção os empregados foram orientados e treinados sobre os cuidados, guarda e conservação dos EPI''s', FALSE, TRUE);
    END IF;
END $$;
