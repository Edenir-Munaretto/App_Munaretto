-- Esquema de Banco de Dados PostgreSQL (Supabase) para o App Munaretto Web

-- Habilita extensão UUID se necessário
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- TABELA: clientes
CREATE TABLE IF NOT EXISTS clientes (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(255) NOT NULL,
    cpf_cnpj VARCHAR(50) NOT NULL UNIQUE,
    endereco TEXT NOT NULL,
    cidade VARCHAR(100),
    cep VARCHAR(20),
    nota_ps TEXT,
    valor_da_obra VARCHAR(100),
    valor_de_devolucao VARCHAR(100),
    data_cadastro TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    ativo BOOLEAN DEFAULT TRUE
);

-- TABELA: obras_cliente (obras adicionais do cadastro de clientes)
-- Separada de `obras` (módulo O.S) de propósito: o O.S não enxerga estes
-- registros. A primeira obra continua nos campos do próprio cliente e as
-- demais ficam aqui, com seus próprios dados de projeto e valores.
CREATE TABLE IF NOT EXISTS obras_cliente (
    id SERIAL PRIMARY KEY,
    cliente_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    nome VARCHAR(255) NOT NULL,
    nota_ps TEXT,
    endereco TEXT,
    cidade VARCHAR(100),
    cep VARCHAR(20),
    valor_da_obra VARCHAR(100),
    valor_de_devolucao VARCHAR(100),
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_obras_cliente_cliente ON obras_cliente (cliente_id);

-- TABELA: documentos_gerados
CREATE TABLE IF NOT EXISTS documentos_gerados (
    id SERIAL PRIMARY KEY,
    cliente_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
    tipo_documento VARCHAR(100) NOT NULL,
    formato VARCHAR(50) NOT NULL,
    caminho_arquivo TEXT NOT NULL, -- URL do arquivo no Supabase Storage
    data_geracao TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: fluxo_caixa
CREATE TABLE IF NOT EXISTS fluxo_caixa (
    id SERIAL PRIMARY KEY,
    mes_referencia VARCHAR(50) NOT NULL,
    rendimento_usina1 NUMERIC(12, 2) DEFAULT 0.00,
    rendimento_usina2 NUMERIC(12, 2) DEFAULT 0.00,
    rendimento_usina3 NUMERIC(12, 2) DEFAULT 0.00,
    despesa_contabilidade NUMERIC(12, 2) DEFAULT 0.00,
    despesa_internet NUMERIC(12, 2) DEFAULT 0.00,
    despesa_lavagem NUMERIC(12, 2) DEFAULT 0.00,
    despesa_manutencao NUMERIC(12, 2) DEFAULT 0.00,
    despesa_imposto NUMERIC(12, 2) DEFAULT 0.00,
    despesa_taxa NUMERIC(12, 2) DEFAULT 0.00,
    despesa_diversas NUMERIC(12, 2) DEFAULT 0.00,
    total_liquido NUMERIC(12, 2) DEFAULT 0.00,
    data_registro TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: gestao_ferias
CREATE TABLE IF NOT EXISTS gestao_ferias (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(255) NOT NULL,
    data_inicio DATE NOT NULL,
    dias_abono INTEGER NOT NULL DEFAULT 0,
    dias_gozo INTEGER NOT NULL DEFAULT 30,
    data_retorno DATE NOT NULL,
    data_limite DATE NOT NULL,
    departamento VARCHAR(100),
    saldo_anterior INTEGER DEFAULT 0,
    dias_utilizados INTEGER DEFAULT 0,
    motivo_cancelamento TEXT,
    status VARCHAR(50) DEFAULT 'Agendado',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    data_registro TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Trigger para atualizar automaticamente o updated_at na tabela gestao_ferias
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

DROP TRIGGER IF EXISTS trg_update_ferias_updated_at ON gestao_ferias;
CREATE TRIGGER trg_update_ferias_updated_at
    BEFORE UPDATE ON gestao_ferias
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- TABELA: comprovantes
CREATE TABLE IF NOT EXISTS comprovantes (
    id SERIAL PRIMARY KEY,
    tipo_documento VARCHAR(100) NOT NULL,
    numero_nf VARCHAR(100),
    data_emissao DATE,
    nome VARCHAR(255),
    cnpj VARCHAR(50),
    local_servico VARCHAR(255),
    valor_total NUMERIC(12, 2) DEFAULT 0.00,
    base_calculo NUMERIC(12, 2) DEFAULT 0.00,
    valor_inss NUMERIC(12, 2) DEFAULT 0.00,
    valor_iss NUMERIC(12, 2) DEFAULT 0.00,
    valor_liquido NUMERIC(12, 2) DEFAULT 0.00,
    data_pagamento DATE,
    data_vencimento DATE,
    descricao TEXT,
    forma_pagamento VARCHAR(50),
    valor_pago NUMERIC(12, 2) DEFAULT 0.00,
    valor_juros NUMERIC(12, 2) DEFAULT 0.00,
    data_registro TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: controle_recebimentos
CREATE TABLE IF NOT EXISTS controle_recebimentos (
    id SERIAL PRIMARY KEY,
    nome_cliente VARCHAR(255) NOT NULL,
    data_inicio DATE,
    valor_da_obra NUMERIC(12, 2) DEFAULT 0.00,
    valor_de_devolucao NUMERIC(12, 2) DEFAULT 0.00,
    pag_cliente NUMERIC(12, 2) DEFAULT 0.00,
    emissao_nf DATE,
    nota_ps VARCHAR(100),
    cessao VARCHAR(10) DEFAULT 'nao',
    data_registro TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Para tabelas já existentes, adicione a coluna com:
-- ALTER TABLE controle_recebimentos ADD COLUMN IF NOT EXISTS nota_ps VARCHAR(100);

-- TABELA: usuarios
CREATE TABLE IF NOT EXISTS usuarios (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    senha TEXT NOT NULL,
    permissoes JSONB DEFAULT '[]'::jsonb,
    ativo BOOLEAN DEFAULT TRUE,
    precisa_trocar_senha BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Migração segura: adiciona a coluna somente se ainda não existir.
-- Necessário porque "CREATE TABLE IF NOT EXISTS" é ignorado quando a tabela já existe.
ALTER TABLE IF EXISTS usuarios ADD COLUMN IF NOT EXISTS precisa_trocar_senha BOOLEAN DEFAULT FALSE;

-- TABELA: notificacoes
CREATE TABLE IF NOT EXISTS notificacoes (
    id SERIAL PRIMARY KEY,
    tipo VARCHAR(50) DEFAULT 'ferias',
    titulo VARCHAR(255) NOT NULL,
    mensagem TEXT NOT NULL,
    destinatario VARCHAR(255), -- e-mail do usuário que deve visualizar/confirmar
    ferias_id INTEGER,
    lida BOOLEAN DEFAULT FALSE,
    criada_por VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Migração segura: adiciona a coluna somente se ainda não existir.
-- Necessário porque "CREATE TABLE IF NOT EXISTS" é ignorado quando a tabela já existe.
ALTER TABLE IF EXISTS notificacoes ADD COLUMN IF NOT EXISTS veiculo_documento_id INTEGER;

CREATE INDEX IF NOT EXISTS idx_notificacoes_destinatario ON notificacoes (destinatario);
CREATE INDEX IF NOT EXISTS idx_notificacoes_lida ON notificacoes (lida);

-- TABELA: funcionarios
CREATE TABLE IF NOT EXISTS funcionarios (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(255) NOT NULL,
    cpf VARCHAR(50) NOT NULL UNIQUE,
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================================
-- MÓDULO: SEGURANÇA DO TRABALHO (SST)
-- ============================================================================
-- Tabelas para compliance de NRs: matriz de treinamentos (NR-6, NR-7, NR-10,
-- NR-35 etc.), controle de vencimentos, ASO e Ficha de EPI digital.

-- TABELA: cargos (funções da empresa)
CREATE TABLE IF NOT EXISTS cargos (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(255) NOT NULL UNIQUE,
    descricao TEXT,
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: treinamentos (catálogo de cursos obrigatórios - NRs)
CREATE TABLE IF NOT EXISTS treinamentos (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(255) NOT NULL,
    norma VARCHAR(100),
    tipo VARCHAR(100),
    validade_meses INTEGER,          -- periodicidade de reciclagem (NULL = sem validade)
    carga_horaria INTEGER,
    instituicao VARCHAR(255),
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: matriz_treinamentos (vínculo cargo x curso obrigatório)
CREATE TABLE IF NOT EXISTS matriz_treinamentos (
    id SERIAL PRIMARY KEY,
    cargo_id INTEGER NOT NULL REFERENCES cargos(id) ON DELETE CASCADE,
    treinamento_id INTEGER NOT NULL REFERENCES treinamentos(id) ON DELETE CASCADE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (cargo_id, treinamento_id)
);

-- Funcionários passam a ter cargo para a matriz de treinamentos
ALTER TABLE IF EXISTS funcionarios ADD COLUMN IF NOT EXISTS cargo_id INTEGER REFERENCES cargos(id);

-- Funcionários podem acumular uma 2ª função. A matriz de treinamentos passa a
-- considerar os cursos obrigatórios de ambos os cargos (cargo_id e cargo_id_2).
ALTER TABLE IF EXISTS funcionarios ADD COLUMN IF NOT EXISTS cargo_id_2 INTEGER REFERENCES cargos(id);

-- Marca a exclusão lógica separada da inativação, para que as estatísticas
-- possam somar apenas ativos + inativos sem considerar os excluídos.
ALTER TABLE IF EXISTS funcionarios ADD COLUMN IF NOT EXISTS excluido BOOLEAN DEFAULT FALSE;

-- Desligamento: o cadastro e o histórico são preservados. `desligado` separa
-- o desligamento definitivo de uma inativação temporária (afastamento).
ALTER TABLE IF EXISTS funcionarios ADD COLUMN IF NOT EXISTS desligado BOOLEAN DEFAULT FALSE;
ALTER TABLE IF EXISTS funcionarios ADD COLUMN IF NOT EXISTS data_desligamento DATE;
ALTER TABLE IF EXISTS funcionarios ADD COLUMN IF NOT EXISTS motivo_desligamento VARCHAR(100);
ALTER TABLE IF EXISTS funcionarios ADD COLUMN IF NOT EXISTS observacao_desligamento TEXT;
ALTER TABLE IF EXISTS funcionarios ADD COLUMN IF NOT EXISTS desligado_por VARCHAR(255);

UPDATE funcionarios SET desligado = FALSE WHERE desligado IS NULL;

CREATE INDEX IF NOT EXISTS idx_funcionarios_status ON funcionarios (ativo, desligado, excluido);

-- Vínculo do login ao funcionário (responsável de equipe). A coluna já era
-- usada pelo backend; documentada aqui para instalações novas.
ALTER TABLE IF EXISTS usuarios ADD COLUMN IF NOT EXISTS funcionario_id INTEGER;
CREATE INDEX IF NOT EXISTS idx_usuarios_funcionario ON usuarios (funcionario_id);

-- TABELA: funcionario_treinamentos (cursos realizados pelos funcionários)
CREATE TABLE IF NOT EXISTS funcionario_treinamentos (
    id SERIAL PRIMARY KEY,
    funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
    treinamento_id INTEGER NOT NULL REFERENCES treinamentos(id),
    funcionario_nome VARCHAR(255),
    treinamento_nome VARCHAR(255),
    norma VARCHAR(100),
    data_realizacao DATE,
    data_validade DATE,
    carga_horaria INTEGER,
    certificado_url TEXT,
    observacao TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: aso (Atestado de Saúde Ocupacional - NR-7)
CREATE TABLE IF NOT EXISTS aso (
    id SERIAL PRIMARY KEY,
    funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
    funcionario_nome VARCHAR(255),
    tipo_exame VARCHAR(50),          -- admissional | periodico | retorno_trabalho | mudanca_funcao | demissional
    data_exame DATE,
    data_validade DATE,              -- somente exames periódicos possuem validade
    validade_meses INTEGER,
    medico_responsavel VARCHAR(255),
    clinica VARCHAR(255),
    resultado VARCHAR(50),           -- apto | apto_com_restricao | inapto
    observacao TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: epis (catálogo de EPIs com controle de CA - NR-6)
CREATE TABLE IF NOT EXISTS epis (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(255) NOT NULL,
    categoria VARCHAR(100),
    ca_numero VARCHAR(50),
    fabricante VARCHAR(255),
    ca_validade DATE,
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: funcionario_epis (Ficha de EPI digital - entregas aos funcionários)
CREATE TABLE IF NOT EXISTS funcionario_epis (
    id SERIAL PRIMARY KEY,
    funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
    epi_id INTEGER NOT NULL REFERENCES epis(id),
    funcionario_nome VARCHAR(255),
    epi_nome VARCHAR(255),
    ca_numero VARCHAR(50),
    data_entrega DATE,
    data_devolucao DATE,
    quantidade INTEGER DEFAULT 1,
    observacao TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_ft_funcionario ON funcionario_treinamentos (funcionario_id);
CREATE INDEX IF NOT EXISTS idx_aso_funcionario ON aso (funcionario_id);
CREATE INDEX IF NOT EXISTS idx_fepi_funcionario ON funcionario_epis (funcionario_id);

-- ============================================================================
-- MÓDULO: MANUTENÇÃO
-- ============================================================================
-- Controle da frota: cadastro de veículos (modelo e placa), acompanhamento
-- individual de manutenções (o que foi feito, em qual data e em qual oficina)
-- e lista de equipamentos de cada veículo (checklist).

-- TABELA: veiculos (cadastro da frota)
CREATE TABLE IF NOT EXISTS veiculos (
    id SERIAL PRIMARY KEY,
    modelo VARCHAR(255) NOT NULL,
    placa VARCHAR(20) NOT NULL UNIQUE,
    observacao TEXT,
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: manutencoes (histórico de serviços por veículo)
CREATE TABLE IF NOT EXISTS manutencoes (
    id SERIAL PRIMARY KEY,
    veiculo_id INTEGER NOT NULL REFERENCES veiculos(id) ON DELETE CASCADE,
    tipo VARCHAR(100) NOT NULL,          -- Manutenção | Troca de pneus | Revisão | etc.
    descricao TEXT,                      -- o que foi feito
    data_servico DATE NOT NULL,
    oficina VARCHAR(255),
    valor NUMERIC(12, 2) DEFAULT 0.00,
    km_odometro INTEGER,
    observacao TEXT,
    conta_pagar_id INTEGER, -- vínculo opcional com contas_pagar (rastreabilidade)
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: veiculo_equipamentos (checklist de equipamentos por veículo)
CREATE TABLE IF NOT EXISTS veiculo_equipamentos (
    id SERIAL PRIMARY KEY,
    veiculo_id INTEGER NOT NULL REFERENCES veiculos(id) ON DELETE CASCADE,
    equipamento VARCHAR(255) NOT NULL,   -- ex.: macaco, estepe, triângulo, extintor...
    quantidade INTEGER DEFAULT 1,
    observacao TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_manutencao_veiculo ON manutencoes (veiculo_id);
CREATE INDEX IF NOT EXISTS idx_vequi_veiculo ON veiculo_equipamentos (veiculo_id);

-- TABELA: equipamento_reposicoes (histórico de reposições/substituições de
-- equipamentos por veículo: data, quantidade e observação de cada troca).
CREATE TABLE IF NOT EXISTS equipamento_reposicoes (
    id SERIAL PRIMARY KEY,
    equipamento_id INTEGER NOT NULL REFERENCES veiculo_equipamentos(id) ON DELETE CASCADE,
    veiculo_id INTEGER NOT NULL REFERENCES veiculos(id) ON DELETE CASCADE,
    data_reposicao DATE NOT NULL,
    quantidade INTEGER NOT NULL DEFAULT 1,
    observacao TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_equip_reposicao_equipamento ON equipamento_reposicoes (equipamento_id);
CREATE INDEX IF NOT EXISTS idx_equip_reposicao_veiculo ON equipamento_reposicoes (veiculo_id);

-- TABELA: veiculo_documentos (documentos de cada veículo da frota)
-- O arquivo em si (PDF/imagem) NÃO fica no banco: é armazenado em um bucket
-- privado no Backblaze B2. Aqui ficam apenas os metadados, a chave do objeto
-- no bucket e a data de validade de cada documento (CRLV, cronotacógrafo, etc.).
CREATE TABLE IF NOT EXISTS veiculo_documentos (
    id SERIAL PRIMARY KEY,
    veiculo_id INTEGER NOT NULL REFERENCES veiculos(id) ON DELETE CASCADE,
    tipo VARCHAR(100) NOT NULL,            -- ex.: CRLV, Certificado do Cronotacógrafo
    nome_original VARCHAR(500) NOT NULL,   -- nome do arquivo enviado
    tamanho_bytes BIGINT NOT NULL,
    mime_type VARCHAR(100) NOT NULL,
    bucket_key TEXT NOT NULL UNIQUE,       -- chave do objeto no bucket B2
    data_validade DATE,                    -- data de validade do documento
    observacao TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_veic_doc_veiculo ON veiculo_documentos (veiculo_id);

-- ============================================================================
-- MÓDULO: DEVOLUÇÕES CELESC
-- ============================================================================
-- Controle de devolução de materiais à CELESC. Enquanto a data de devolução
-- não for preenchida, o status permanece "Aberto"; ao preencher, passa a
-- "Fechado". O status é CALCULADO pela API em tempo de leitura (não é coluna).

-- TABELA: devolucoes_celesc
-- Os dados chegam em etapas: o cadastro (consumidor/Nota PS) é feito primeiro,
-- a data de entrega quando o material chega e a data de devolução após o
-- serviço. Por isso data_entrega e data_devolucao são opcionais.
CREATE TABLE IF NOT EXISTS devolucoes_celesc (
    id SERIAL PRIMARY KEY,
    consumidor VARCHAR(255) NOT NULL,
    nota_ps VARCHAR(100),
    data_entrega DATE,
    data_devolucao DATE,
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Para bancos que já têm a tabela criada com data_entrega NOT NULL.
ALTER TABLE IF EXISTS devolucoes_celesc ALTER COLUMN data_entrega DROP NOT NULL;

CREATE INDEX IF NOT EXISTS idx_devol_celesc_consumidor ON devolucoes_celesc (consumidor);
CREATE INDEX IF NOT EXISTS idx_devol_celesc_nota_ps ON devolucoes_celesc (nota_ps);
CREATE INDEX IF NOT EXISTS idx_devol_celesc_data_devolucao ON devolucoes_celesc (data_devolucao);

DROP TRIGGER IF EXISTS trg_update_devolucoes_celesc_updated_at ON devolucoes_celesc;
CREATE TRIGGER trg_update_devolucoes_celesc_updated_at
    BEFORE UPDATE ON devolucoes_celesc
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- ROW LEVEL SECURITY (RLS)
-- ============================================================================
-- O backend acessa o Supabase com a chave de service role, que por definição
-- BURLA o RLS. Por isso as políticas abaixo permitem acesso ao service_role
-- e NEGAM acesso a anon/authenticated (funções/vídeos/anônimos não autenticados).
--
-- COMO APLICAR NO SUPABASE:
--   1. Acesse: Supabase Dashboard > seu projeto > SQL Editor.
--   2. Cole TODO o conteúdo deste arquivo (ou apenas a seção RLS abaixo).
--   3. Execute o script.
--   4. IMPORTANTE: toda tabela deve ter RLS ENABLED para valer o bloqueio.
--      O script abaixo habilita RLS em todas as tabelas existentes.
--
-- Nota: a chave `SUPABASE_KEY` utilizada NO BACKEND deve ser a SERVICE ROLE key,
-- e jamais deve ser exposta no frontend. O frontend deve se comunicar apenas
-- com a API FastAPI.

-- Habilita RLS em todas as tabelas (idempotente se repetido).
ALTER TABLE IF EXISTS clientes           ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS obras_cliente      ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS documentos_gerados ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS fluxo_caixa        ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS gestao_ferias      ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS comprovantes       ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS controle_recebimentos ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS usuarios           ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS notificacoes       ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS funcionarios       ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS cargos             ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS treinamentos       ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS matriz_treinamentos ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS funcionario_treinamentos ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS aso                ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS epis               ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS funcionario_epis   ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS veiculos           ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS manutencoes        ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS veiculo_equipamentos ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS equipamento_reposicoes ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS veiculo_documentos ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS devolucoes_celesc ENABLE ROW LEVEL SECURITY;

-- ============================================================================
-- POLÍTICAS RLS PARA service_role
-- O resto do mundo (anon, authenticated) fica bloqueado por padrão.
-- Cada bloco é idempotente (DROP antes de CREATE) e pode ser re-executado.
--
-- IMPORTANTE: com RLS ativo, anon/authenticated perdem acesso. O backend só
-- continua acessando se SUPABASE_KEY (.env) for a SERVICE ROLE key. Configure
-- ANTES de rodar este trecho, senão o app para de ler/escrever os dados.
-- ============================================================================

DROP POLICY IF EXISTS "service_role_full_clientes" ON clientes;
CREATE POLICY "service_role_full_clientes" ON clientes
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_obras_cliente" ON obras_cliente;
CREATE POLICY "service_role_full_obras_cliente" ON obras_cliente
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_documentos_gerados" ON documentos_gerados;
CREATE POLICY "service_role_full_documentos_gerados" ON documentos_gerados
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_fluxo_caixa" ON fluxo_caixa;
CREATE POLICY "service_role_full_fluxo_caixa" ON fluxo_caixa
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_gestao_ferias" ON gestao_ferias;
CREATE POLICY "service_role_full_gestao_ferias" ON gestao_ferias
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_comprovantes" ON comprovantes;
CREATE POLICY "service_role_full_comprovantes" ON comprovantes
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_controle_recebimentos" ON controle_recebimentos;
CREATE POLICY "service_role_full_controle_recebimentos" ON controle_recebimentos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_usuarios" ON usuarios;
CREATE POLICY "service_role_full_usuarios" ON usuarios
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_notificacoes" ON notificacoes;
CREATE POLICY "service_role_full_notificacoes" ON notificacoes
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_funcionarios" ON funcionarios;
CREATE POLICY "service_role_full_funcionarios" ON funcionarios
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_cargos" ON cargos;
CREATE POLICY "service_role_full_cargos" ON cargos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_treinamentos" ON treinamentos;
CREATE POLICY "service_role_full_treinamentos" ON treinamentos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_matriz_treinamentos" ON matriz_treinamentos;
CREATE POLICY "service_role_full_matriz_treinamentos" ON matriz_treinamentos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_funcionario_treinamentos" ON funcionario_treinamentos;
CREATE POLICY "service_role_full_funcionario_treinamentos" ON funcionario_treinamentos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_aso" ON aso;
CREATE POLICY "service_role_full_aso" ON aso
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_epis" ON epis;
CREATE POLICY "service_role_full_epis" ON epis
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_funcionario_epis" ON funcionario_epis;
CREATE POLICY "service_role_full_funcionario_epis" ON funcionario_epis
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_veiculos" ON veiculos;
CREATE POLICY "service_role_full_veiculos" ON veiculos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_manutencoes" ON manutencoes;
CREATE POLICY "service_role_full_manutencoes" ON manutencoes
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_veiculo_equipamentos" ON veiculo_equipamentos;
CREATE POLICY "service_role_full_veiculo_equipamentos" ON veiculo_equipamentos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_equipamento_reposicoes" ON equipamento_reposicoes;
CREATE POLICY "service_role_full_equipamento_reposicoes" ON equipamento_reposicoes
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_veiculo_documentos" ON veiculo_documentos;
CREATE POLICY "service_role_full_veiculo_documentos" ON veiculo_documentos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_devolucoes_celesc" ON devolucoes_celesc;
CREATE POLICY "service_role_full_devolucoes_celesc" ON devolucoes_celesc
    FOR ALL TO service_role USING (true) WITH CHECK (true);

-- ============================================================================
-- TABELA: certificados (metadados de documentos do módulo SST)
-- O arquivo em si (PDF/imagem) NÃO fica no banco: é armazenado em um bucket
-- PRIVADO no Backblaze B2. Aqui ficam apenas os metadados e a chave do objeto
-- no bucket. O acesso é feito por presigned URL temporária (15 min).
--
-- `tipo_registro` diz de qual entidade o documento é anexo:
--   'treinamento' -> registro da tabela funcionario_treinamentos
--   'aso'         -> registro da tabela aso
-- A unicidade é por (tipo_registro, registro_id): um documento por registro.
-- ============================================================================
CREATE TABLE IF NOT EXISTS certificados (
    id SERIAL PRIMARY KEY,
    tipo_registro VARCHAR(20) NOT NULL DEFAULT 'treinamento',
    colaborador_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
    registro_id INTEGER NOT NULL,
    nome_original VARCHAR(500) NOT NULL,
    tamanho_bytes BIGINT NOT NULL,
    mime_type VARCHAR(100) NOT NULL,
    bucket_key TEXT NOT NULL UNIQUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Migração de bancos criados com o formato antigo (coluna registro_treinamento_id):
-- PRECISA rodar ANTES dos índices sobre (tipo_registro, registro_id), pois a
-- tabela já existente não tem essas colunas ainda.
--  1. adiciona tipo_registro (default 'treinamento' preserva os registros atuais);
--  2. renomeia a coluna para registro_id (Postgres não tem RENAME COLUMN IF EXISTS,
--     por isso usa um bloco DO condicional);
--  3. remove o vínculo/FK e a unicidade por coluna única (agora é composta).
ALTER TABLE IF EXISTS certificados
    ADD COLUMN IF NOT EXISTS tipo_registro VARCHAR(20) NOT NULL DEFAULT 'treinamento';

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'certificados'
          AND column_name = 'registro_treinamento_id'
    ) THEN
        ALTER TABLE certificados RENAME COLUMN registro_treinamento_id TO registro_id;
    END IF;
END
$$;

ALTER TABLE IF EXISTS certificados
    DROP CONSTRAINT IF EXISTS certificados_registro_treinamento_id_fkey;

ALTER TABLE IF EXISTS certificados
    DROP CONSTRAINT IF EXISTS certificados_registro_treinamento_id_key;

-- Unicidade por entidade de origem (treinamento ou ASO) — depois da migração.
CREATE UNIQUE INDEX IF NOT EXISTS uq_certificados_tipo_registro ON certificados (tipo_registro, registro_id);

CREATE INDEX IF NOT EXISTS idx_cert_colaborador ON certificados (colaborador_id);

ALTER TABLE IF EXISTS certificados ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "service_role_full_certificados" ON certificados;
CREATE POLICY "service_role_full_certificados" ON certificados
    FOR ALL TO service_role USING (true) WITH CHECK (true);

-- ============================================================================
-- TABELA: sst_documentos (Documentos Diversos do módulo SST)
-- Pasta de documentos avulsos (PDF/imagem) com upload/download pelo usuário.
-- O arquivo NÃO fica no banco: é armazenado no bucket privado do Backblaze B2.
-- `tamanho_original` registra o tamanho enviado ANTES da compactação (para
-- mostrar a economia de espaço); `tamanho_bytes` é o que foi efetivamente salvo.
-- ============================================================================
CREATE TABLE IF NOT EXISTS sst_documentos (
    id SERIAL PRIMARY KEY,
    nome_original VARCHAR(500) NOT NULL,
    tamanho_bytes BIGINT NOT NULL,
    tamanho_original BIGINT,
    mime_type VARCHAR(100) NOT NULL,
    bucket_key TEXT NOT NULL UNIQUE,
    criado_por VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE IF EXISTS sst_documentos ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "service_role_full_sst_documentos" ON sst_documentos;
CREATE POLICY "service_role_full_sst_documentos" ON sst_documentos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

-- ============================================================================
-- MÓDULO: CONTROLE DE ORDENS DE SERVIÇO (O.S.)
-- ============================================================================
-- Gestão de Ordens de Serviço de obras: cadastro de obras (por cliente),
-- equipes (com membros e líder), catálogo de produtos/insumos, a O.S em si
-- (com itens orçados), lançamento de materiais aplicados, apontamentos de
-- horas (H.H.) e histórico/linha do tempo de transições de status.
--
-- MÁQUINA DE ESTADOS (validada também no backend):
--   rascunho     -> aberta | cancelada
--   aberta       -> em_andamento | cancelada
--   em_andamento -> concluida | cancelada
--   concluida    -> (encerrada; NÃO volta ao funil — reabertura desativada)
--   cancelada    -> (encerrada; NÃO volta ao funil — reabertura desativada)
-- Regra crítica: transição para 'cancelada' EXIGE justificativa (>= 5
-- caracteres); a foto de evidência é opcional.

-- Valor/hora do funcionário para cálculo do Custo Real de Mão de Obra (H.H.)
-- e e-mail institucional usado para vincular o login (usuarios.email) ao
-- registro do funcionário (equipes, apontamentos).
ALTER TABLE IF EXISTS funcionarios ADD COLUMN IF NOT EXISTS valor_hora NUMERIC(10, 2);
ALTER TABLE IF EXISTS funcionarios ADD COLUMN IF NOT EXISTS email VARCHAR(255);

-- TABELA: obras (cada obra pertence a um cliente - relação 1:N)
CREATE TABLE IF NOT EXISTS obras (
    id SERIAL PRIMARY KEY,
    -- Cliente dono da obra: opcional — obras de terceiros (ex.: Celesc) não
    -- precisam estar no cadastro de clientes. Quando presente, o app usa as
    -- informações do cadastro; quando ausente, usa `cliente_celesc`.
    cliente_id INTEGER REFERENCES clientes(id),
    nome VARCHAR(255) NOT NULL,
    endereco TEXT,
    cidade VARCHAR(100),
    -- Nome/contrato exibido quando a obra é de cliente fora do cadastro
    -- (ex.: "Celesc — Regional X"). Mutuamente exclusivo com cliente_id.
    cliente_celesc VARCHAR(255),
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Carta de término (conclusão) da obra: dados preenchidos no PainelObra,
-- usados para regenerar o PDF (1 término por obra — substituível).
ALTER TABLE IF EXISTS obras ADD COLUMN IF NOT EXISTS termino_dados JSONB;

-- TABELA: equipes (grupos de trabalho que executam as O.S)
CREATE TABLE IF NOT EXISTS equipes (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(255) NOT NULL UNIQUE,
    numero VARCHAR(20),                 -- número de identificação impresso no modelo de O.S
    descricao TEXT,
    ativa BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: equipe_membros (N:N entre equipes e funcionarios, com flag de líder)
CREATE TABLE IF NOT EXISTS equipe_membros (
    id SERIAL PRIMARY KEY,
    equipe_id INTEGER NOT NULL REFERENCES equipes(id) ON DELETE CASCADE,
    funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
    lider BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (equipe_id, funcionario_id)
);

-- TABELA: produtos (catálogo de materiais/insumos)
-- CONTRATOS INDEPENDENTES: cada contrato (tipo de O.S) tem o SEU catálogo.
-- O mesmo código pode existir em contratos diferentes (registros separados);
-- a unicidade vale DENTRO do contrato (índices parciais abaixo). NULL em
-- `tipo` = serviço legado (disponível em todos os contratos, único por código).
CREATE TABLE IF NOT EXISTS produtos (
    id SERIAL PRIMARY KEY,
    codigo VARCHAR(50),                      -- opcional: código de barras/SKU p/ bipagem
    nome TEXT NOT NULL,                      -- descrição do serviço (listas oficiais passam de 255)
    unidade VARCHAR(20) DEFAULT 'UN',        -- UN | m | m² | kg | L | saca ...
    preco_unitario NUMERIC(12, 2) DEFAULT 0.00,
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Bancos criados antes desta mudança mantêm VARCHAR(255): amplia para TEXT
-- (idempotente — pode rodar sempre junto do schema).
ALTER TABLE IF EXISTS produtos ALTER COLUMN nome TYPE TEXT;

-- Catálogo de serviços por CONTRATO (tipo de O.S): cada tipo de O.S
-- (construcao/manutencao/linha_viva) só pode lançar serviços do seu contrato.
-- NULL = serviço legado, disponível em todos os contratos.
ALTER TABLE IF EXISTS produtos ADD COLUMN IF NOT EXISTS tipo VARCHAR(20);

-- Qtd USC especial (quantidade de unidades de serviço de construção adicionais).
ALTER TABLE IF EXISTS produtos ADD COLUMN IF NOT EXISTS qtd_usc_especial NUMERIC(12, 2) DEFAULT 0;

-- Código do serviço quando aplicado como USC ESPECIAL (bipagem/distinção de
-- item na prestação de contas). A descrição do serviço é a mesma; o código
-- muda conforme o tipo escolhido no lançamento (normal -> codigo, especial ->
-- codigo_especial).
ALTER TABLE IF EXISTS produtos ADD COLUMN IF NOT EXISTS codigo_especial VARCHAR(50);

-- Unicidade POR CONTRATO (removida a unicidade global de codigo/codigo_especial
-- — os contratos são independentes e podem repetir o mesmo código):
--   * dentro do mesmo contrato (tipo NOT NULL) o código não se repete;
--   * legados (tipo NULL) permanecem únicos entre si por código.
-- Idempotente: pode rodar sempre junto do schema.
ALTER TABLE IF EXISTS produtos DROP CONSTRAINT IF EXISTS produtos_codigo_key;
ALTER TABLE IF EXISTS produtos DROP CONSTRAINT IF EXISTS produtos_codigo_especial_key;

CREATE UNIQUE INDEX IF NOT EXISTS uq_produtos_codigo_tipo
    ON produtos (codigo, tipo) WHERE tipo IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_produtos_codigo_legado
    ON produtos (codigo) WHERE tipo IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_produtos_codigo_especial_tipo
    ON produtos (codigo_especial, tipo) WHERE tipo IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_produtos_codigo_especial_legado
    ON produtos (codigo_especial) WHERE tipo IS NULL;

-- Versão do catálogo (Modo Campo): o tablet consulta só um token de versão no
-- refresh e rebaixa o catálogo apenas quando algo muda. Insert/update alteram
-- `updated_at` (trigger); exclusões mudam a contagem usada no token.
ALTER TABLE IF EXISTS produtos ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP;

DROP TRIGGER IF EXISTS trg_update_produtos_updated_at ON produtos;
CREATE TRIGGER trg_update_produtos_updated_at
    BEFORE UPDATE ON produtos
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- TABELA: ordens_servico
-- `codigo` é gerado no backend no formato OS-<ANO>-<NNNN> (sequencial por ano).
CREATE TABLE IF NOT EXISTS ordens_servico (
    id SERIAL PRIMARY KEY,
    codigo VARCHAR(20) NOT NULL UNIQUE,
    obra_id INTEGER NOT NULL REFERENCES obras(id),
    equipe_id INTEGER REFERENCES equipes(id),
    status VARCHAR(20) NOT NULL DEFAULT 'rascunho'
        CHECK (status IN ('rascunho', 'aberta', 'em_andamento', 'concluida', 'cancelada')),
    prioridade VARCHAR(10) NOT NULL DEFAULT 'media'
        CHECK (prioridade IN ('baixa', 'media', 'alta', 'critica')),
    data_abertura TIMESTAMP WITH TIME ZONE,
    prazo_entrega DATE,
    data_fim TIMESTAMP WITH TIME ZONE,
    descricao_escopo TEXT,
    custo_mo_orcado NUMERIC(12, 2) DEFAULT 0.00,   -- mão de obra prevista (R$)
    criado_por VARCHAR(255),                        -- e-mail do usuário criador
    -- Campos do modelo de impressão da O.S (capa de campo).
    -- 'manutencao' usa o mesmo layout de 'construcao' (o CHECK abaixo também
    -- foi aplicado em produção: ALTER TABLE ... DROP/ADD CONSTRAINT).
    tipo VARCHAR(20) NOT NULL DEFAULT 'construcao'
        CHECK (tipo IN ('construcao', 'manutencao', 'linha_viva')),
    agencia VARCHAR(100),
    municipio VARCHAR(100),
    local_servico TEXT,
    bt_energizado BOOLEAN DEFAULT FALSE,
    at_energizado_bloqueio BOOLEAN DEFAULT FALSE,
    bloqueio BOOLEAN DEFAULT FALSE,
    hora_desligar TIME,
    hora_religar TIME,
    alimentador VARCHAR(100),
    chave VARCHAR(100),
    obs TEXT,
    -- O.S retroativa: execução registrada em papel depois do serviço feito.
    -- Ver scripts/adicionar_os_retroativa.sql (migração idempotente).
    retroativa BOOLEAN NOT NULL DEFAULT FALSE,
    checklist_dispensado BOOLEAN NOT NULL DEFAULT FALSE,
    data_execucao DATE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Colunas de O.S retroativa em bancos que já existiam (idempotente).
ALTER TABLE IF EXISTS ordens_servico ADD COLUMN IF NOT EXISTS retroativa BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE IF EXISTS ordens_servico ADD COLUMN IF NOT EXISTS checklist_dispensado BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE IF EXISTS ordens_servico ADD COLUMN IF NOT EXISTS data_execucao DATE;

DROP TRIGGER IF EXISTS trg_update_os_updated_at ON ordens_servico;
CREATE TRIGGER trg_update_os_updated_at
    BEFORE UPDATE ON ordens_servico
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- TABELA: os_materiais (lançamento de materiais/insumos aplicados em campo)
CREATE TABLE IF NOT EXISTS os_materiais (
    id SERIAL PRIMARY KEY,
    os_id INTEGER NOT NULL REFERENCES ordens_servico(id) ON DELETE CASCADE,
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    quantidade_usada NUMERIC(12, 3) NOT NULL CHECK (quantidade_usada > 0),
    data_lancamento TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    usuario_email VARCHAR(255),
    observacao TEXT
);

-- Tipo de USC aplicado no lançamento ('normal' ou 'especial'). A quantidade
-- gravada já vem convertida (peças x fator do cadastro do produto).
ALTER TABLE IF EXISTS os_materiais ADD COLUMN IF NOT EXISTS tipo_usc VARCHAR(10) NOT NULL DEFAULT 'normal';

-- Peças aplicadas (sem conversão) e o fator USC usado no lançamento, para
-- reconstruir a conta "peças x USC = total" na listagem do lançamento.
ALTER TABLE IF EXISTS os_materiais ADD COLUMN IF NOT EXISTS quantidade_pecas NUMERIC(12, 3) NOT NULL DEFAULT 0;
ALTER TABLE IF EXISTS os_materiais ADD COLUMN IF NOT EXISTS fator_usc NUMERIC(12, 3) NOT NULL DEFAULT 0;

-- Snapshot do código do serviço aplicado no lançamento (codigo_especial para
-- USC especial, codigo caso contrário). Resolvido no servidor no momento do
-- lançamento; mudanças futuras no cadastro não alteram lançamentos gravados.
ALTER TABLE IF EXISTS os_materiais ADD COLUMN IF NOT EXISTS codigo_servico VARCHAR(50);

-- Chave de idempotência do sync offline ("dispositivo:id_local"): quando um
-- claim de sincronização travado é retomado (reclaim), o lançamento já gravado
-- é devolvido em vez de duplicar o material. NULO = lançamento online/gestor.
ALTER TABLE IF EXISTS os_materiais ADD COLUMN IF NOT EXISTS sync_id_local VARCHAR(96);
CREATE UNIQUE INDEX IF NOT EXISTS idx_os_materiais_sync_id_local
    ON os_materiais (sync_id_local) WHERE sync_id_local IS NOT NULL;

-- TABELA: os_apontamentos (H.H.: Play/Pause por membro da equipe)
-- Cada linha é um bloco de trabalho: `inicio` no Play, `fim`/`minutos` no Pause.
-- Custo Real de M.O. = SUM(minutos) x funcionarios.valor_hora / 60.
CREATE TABLE IF NOT EXISTS os_apontamentos (
    id SERIAL PRIMARY KEY,
    os_id INTEGER NOT NULL REFERENCES ordens_servico(id) ON DELETE CASCADE,
    funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id),
    inicio TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fim TIMESTAMP WITH TIME ZONE,
    minutos_trabalhados INTEGER,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: os_historico (linha do tempo imutável das transições de status)
CREATE TABLE IF NOT EXISTS os_historico (
    id SERIAL PRIMARY KEY,
    os_id INTEGER NOT NULL REFERENCES ordens_servico(id) ON DELETE CASCADE,
    status_anterior VARCHAR(20),
    status_novo VARCHAR(20) NOT NULL,
    justificativa TEXT,                 -- obrigatória quando status_novo = 'cancelada'
    usuario_alteracao VARCHAR(255),     -- e-mail de quem executou a transição
    geolocalizacao_log VARCHAR(100),    -- "lat,lng" capturada no dispositivo
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- TABELA: os_fotos (evidências fotográficas; binário fica no Backblaze B2,
-- aqui ficam apenas metadados e a chave do objeto - acesso via presigned URL)
CREATE TABLE IF NOT EXISTS os_fotos (
    id SERIAL PRIMARY KEY,
    os_id INTEGER NOT NULL REFERENCES ordens_servico(id) ON DELETE CASCADE,
    nome_original VARCHAR(500) NOT NULL,
    tamanho_bytes BIGINT NOT NULL,
    mime_type VARCHAR(100) NOT NULL,
    bucket_key TEXT NOT NULL UNIQUE,
    enviado_por VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    capturado_em TIMESTAMP WITH TIME ZONE
);

-- Data/hora REAL da captura da foto (EXIF do dispositivo), independente do
-- momento em que o arquivo foi enviado/sincronizado. NULL nas fotos antigas;
-- relatórios nesse caso usam created_at como fallback.
ALTER TABLE IF EXISTS os_fotos
    ADD COLUMN IF NOT EXISTS capturado_em TIMESTAMP WITH TIME ZONE;

COMMENT ON COLUMN os_fotos.capturado_em IS
    'Data/hora real da captura (EXIF do dispositivo); created_at continua sendo o registro no servidor.';

-- Vínculo opcional de fotos com itens do checklist de execução (coluna nova).
-- Obs.: criada após os_checklist_itens (mais abaixo) por causa da FK.
-- ALTER TABLE IF EXISTS os_fotos
--     ADD COLUMN IF NOT EXISTS checklist_item_id INTEGER REFERENCES os_checklist_itens(id) ON DELETE SET NULL;

-- ============================================================================
-- CHECKLIST DE EXECUÇÃO DA O.S (libera a execução pela manhã e é conferido
-- na conclusão; relatório final é gerado sob demanda a partir destas tabelas)
--
-- Os itens são copiados do catálogo (os_checklist_modelos) para a O.S no
-- momento da criação (os_checklist_itens = SNAPSHOT): alterações futuras no
-- catálogo não mudam O.S antigas — histórico fiel.
--
-- Catálogo por contrato (`tipo`): se o tipo da O.S tem modelos ativos
-- próprios (ex.: linha_viva), eles substituem o catálogo 'geral' — ver
-- utils/checklist_os.py (_modelos_para_snapshot).
-- ============================================================================
CREATE TABLE IF NOT EXISTS os_checklist_modelos (
    id SERIAL PRIMARY KEY,
    tipo VARCHAR(20) NOT NULL DEFAULT 'geral',   -- 'geral' (padrão) ou tipo da O.S
    grupo INTEGER NOT NULL,                       -- 1 a 5 (ordem de exibição)
    ordem INTEGER NOT NULL,                       -- ordem dentro do grupo
    classificacao VARCHAR(10) NOT NULL,           -- rótulo impresso (ex.: '1.1', '2.4.1')
    pergunta TEXT NOT NULL,
    exige_foto BOOLEAN DEFAULT FALSE,             -- item com evidência fotográfica
    ativo BOOLEAN DEFAULT TRUE,
    UNIQUE (tipo, classificacao)
);

CREATE TABLE IF NOT EXISTS os_checklist_itens (
    id SERIAL PRIMARY KEY,
    os_id INTEGER NOT NULL REFERENCES ordens_servico(id) ON DELETE CASCADE,
    modelo_id INTEGER REFERENCES os_checklist_modelos(id),
    grupo INTEGER NOT NULL,
    ordem INTEGER NOT NULL,
    classificacao VARCHAR(10) NOT NULL,
    pergunta TEXT NOT NULL,
    exige_foto BOOLEAN DEFAULT FALSE,
    UNIQUE (os_id, classificacao)
);

-- Respostas (uma por item). Justificativa é OPCIONAL (decisão de produto:
-- resposta 'não' não bloqueia; o campo existe para contexto quando preenchida).
CREATE TABLE IF NOT EXISTS os_checklist_respostas (
    id SERIAL PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES os_checklist_itens(id) ON DELETE CASCADE,
    resposta VARCHAR(10) NOT NULL CHECK (resposta IN ('sim', 'nao', 'na')),
    justificativa TEXT,                           -- opcional (contexto da resposta)
    respondido_por VARCHAR(255),                  -- e-mail de quem respondeu
    geolocalizacao VARCHAR(100),                  -- "lat,lng" capturada no dispositivo
    foto_id INTEGER REFERENCES os_fotos(id) ON DELETE SET NULL,
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (item_id)
);

-- Vínculo das fotos com os itens do checklist (após as tabelas existirem).
ALTER TABLE IF EXISTS os_fotos
    ADD COLUMN IF NOT EXISTS checklist_item_id INTEGER REFERENCES os_checklist_itens(id) ON DELETE SET NULL;

-- Seed do catálogo padrão de Construção/Manutenção (18 perguntas do modelo
-- oficial, 5 etapas). Idempotente e SINCRONIZADOR: editar pergunta/grupo/
-- ordem/foto aqui e re-rodar o schema aplica a mudança ao catálogo.
INSERT INTO os_checklist_modelos (tipo, grupo, ordem, classificacao, pergunta, exige_foto) VALUES
    ('geral', 1, 1,  '1.1', 'O projeto foi conferido?', FALSE),
    ('geral', 1, 2,  '1.2', 'Os materiais foram conferidos?', FALSE),
    ('geral', 1, 3,  '1.3', 'Os EPI''s, EPC''s e Ferramentas foram conferidos?', FALSE),
    ('geral', 1, 4,  '1.4', 'Os equipamentos e condições do caminhão foram conferidos?', FALSE),
    ('geral', 2, 1,  '2.1', 'Equipe verificou o local dos trabalhos?', FALSE),
    ('geral', 2, 2,  '2.2', 'O superior imediato e a equipe realizou a APR (Análise Preliminar de Risco) e o DDS (Diálogo de Segurança)?', TRUE),
    ('geral', 2, 3,  '2.3', 'Todos os empregados possuem autorização?', FALSE),
    ('geral', 2, 4,  '2.4', 'Todos entenderam os requisitos de segurança?', FALSE),
    ('geral', 2, 5,  '2.5', 'Todos estão bem fisicamente e mentalmente?', FALSE),
    ('geral', 3, 1,  '3.1', 'Foi executado o procedimento de SECCIONAMENTO e BLOQUEIO (Chaves abertas, bloqueadas e sinalizadas)?', TRUE),
    ('geral', 3, 2,  '3.2', 'Foi realizado o teste de funcionamento do detector de tensão e a ausência de tensão na rede?', TRUE),
    ('geral', 3, 3,  '3.3', 'Foram realizados os aterramentos temporários?', TRUE),
    ('geral', 3, 4,  '3.4', 'A área de trabalho encontra-se SINALIZADA e DELIMITADA?', TRUE),
    ('geral', 4, 1,  '4.1', 'Trabalhadores cumprem a regra de NÃO USAR ADORNOS e CELULAR?', FALSE),
    ('geral', 4, 2,  '4.2', 'São adotadas medidas de proteção para TRABALHO EM ALTURA e resgate, conforme NR 35 (Linha de vida)?', FALSE),
    ('geral', 4, 3,  '4.3', 'Trabalhos realizados em dupla?', TRUE),
    ('geral', 5, 1,  '5.1', 'Todos os trabalhadores foram retirados da rede?', FALSE),
    ('geral', 5, 2,  '5.2', 'Foi recebida a DTD?', TRUE)
ON CONFLICT (tipo, classificacao) DO UPDATE SET
    grupo = EXCLUDED.grupo,
    ordem = EXCLUDED.ordem,
    pergunta = EXCLUDED.pergunta,
    exige_foto = EXCLUDED.exige_foto,
    ativo = TRUE;

-- Perguntas do catálogo padrão que saíram do modelo: desativa (não apaga,
-- porque O.S antigas referenciam o modelo) para não entrar em O.S novas.
UPDATE os_checklist_modelos SET ativo = FALSE
 WHERE tipo = 'geral'
   AND classificacao NOT IN (
       '1.1','1.2','1.3','1.4','2.1','2.2','2.3','2.4','2.5',
       '3.1','3.2','3.3','3.4','4.1','4.2','4.3','5.1','5.2'
   );

-- Catálogo EXCLUSIVO do contrato Linha Viva (17 perguntas em 4 etapas).
-- Quando existir modelo ativo do tipo da O.S, o snapshot usa SOMENTE ele
-- (não soma o catálogo 'geral') — ver utils/checklist_os.py.
INSERT INTO os_checklist_modelos (tipo, grupo, ordem, classificacao, pergunta, exige_foto) VALUES
    ('linha_viva', 1, 1, '1.1', 'O projeto foi conferido?', FALSE),
    ('linha_viva', 1, 2, '1.2', 'Os materiais foram conferidos?', FALSE),
    ('linha_viva', 1, 3, '1.3', 'Os EPI''s, EPC''s e Ferramentas foram conferidos?', FALSE),
    ('linha_viva', 1, 4, '1.4', 'Os equipamentos e condições do caminhão foram conferidos?', FALSE),
    ('linha_viva', 1, 5, '1.5', 'Equipe verificou o local dos trabalhos?', FALSE),
    ('linha_viva', 1, 6, '1.6', 'O superior imediato e a equipe realizou a APR (Análise Preliminar de Risco) e o DDS (Diálogo de Segurança)?', TRUE),
    ('linha_viva', 1, 7, '1.7', 'Todos os empregados possuem autorização?', FALSE),
    ('linha_viva', 1, 8, '1.8', 'Todos entenderam os requisitos de segurança?', FALSE),
    ('linha_viva', 1, 9, '1.9', 'Todos estão bem fisicamente e mentalmente?', FALSE),
    ('linha_viva', 2, 1, '2.1', 'Foi confirmado com o COD o bloqueio do alimentador?', FALSE),
    ('linha_viva', 2, 2, '2.2', 'A área de trabalho encontra-se SINALIZADA e DELIMITADA?', TRUE),
    ('linha_viva', 3, 1, '3.1', 'Equipe utilizando EPIs (luva isolante, mangas isolantes) e as luvas isolantes foram testadas?', FALSE),
    ('linha_viva', 3, 2, '3.2', 'Caminhão está devidamente aterrado e sinalizado o aterramento?', FALSE),
    ('linha_viva', 3, 3, '3.3', 'Trabalhos realizados em dupla?', TRUE),
    ('linha_viva', 3, 4, '3.4', 'Instalação e testes de detector de presença de tensão?', TRUE),
    ('linha_viva', 3, 5, '3.5', 'Instalação de coberturas isolantes?', TRUE),
    ('linha_viva', 4, 1, '4.1', 'Comunicar COD liberação da rede para desbloqueio?', FALSE)
ON CONFLICT (tipo, classificacao) DO UPDATE SET
    grupo = EXCLUDED.grupo,
    ordem = EXCLUDED.ordem,
    pergunta = EXCLUDED.pergunta,
    exige_foto = EXCLUDED.exige_foto,
    ativo = TRUE;

-- Perguntas de Linha Viva que saírem do catálogo: desativa (sem apagar).
UPDATE os_checklist_modelos SET ativo = FALSE
 WHERE tipo = 'linha_viva'
   AND classificacao NOT IN (
       '1.1','1.2','1.3','1.4','1.5','1.6','1.7','1.8','1.9',
       '2.1','2.2','3.1','3.2','3.3','3.4','3.5','4.1'
   );

-- ============================================================================
-- TABELAS: desligamentos Celesc (agenda de acompanhamento)
-- ============================================================================
-- Um desligamento por O.S (UNIQUE os_id), criado/atualizado ao imprimir a O.S
-- com a Solicitação de Desligamento. `os_desligamento_equipes` guarda as
-- equipes de apoio, definidas no painel da agenda (não saem na folha CELESC).

CREATE TABLE IF NOT EXISTS os_desligamentos (
    id SERIAL PRIMARY KEY,
    os_id INTEGER NOT NULL UNIQUE REFERENCES ordens_servico(id) ON DELETE CASCADE,
    obra_id INTEGER REFERENCES obras(id) ON DELETE SET NULL,
    agencia VARCHAR(100),
    projeto_sap VARCHAR(255),
    obra VARCHAR(255),
    local TEXT,
    municipio VARCHAR(100),
    data DATE,
    hora_desligar TIME,
    hora_religar TIME,
    alimentador VARCHAR(100),
    chave VARCHAR(100),
    servico TEXT,
    codigo_os VARCHAR(20),
    equipe_numero INTEGER,
    equipe_nome VARCHAR(255),
    encarregado VARCHAR(255),
    substituto VARCHAR(255),
    impresso_em TIMESTAMP WITH TIME ZONE,
    impresso_por VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS os_desligamento_equipes (
    id SERIAL PRIMARY KEY,
    desligamento_id INTEGER NOT NULL REFERENCES os_desligamentos(id) ON DELETE CASCADE,
    equipe_id INTEGER NOT NULL REFERENCES equipes(id) ON DELETE CASCADE,
    equipe_numero INTEGER,
    equipe_nome VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT os_desligamento_equipes_unica UNIQUE (desligamento_id, equipe_id)
);

DROP TRIGGER IF EXISTS trg_update_os_desligamentos_updated_at ON os_desligamentos;
CREATE TRIGGER trg_update_os_desligamentos_updated_at
    BEFORE UPDATE ON os_desligamentos
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Índices de integridade/performance (FKs consultadas com frequência)
CREATE INDEX IF NOT EXISTS idx_obras_cliente ON obras (cliente_id);
CREATE INDEX IF NOT EXISTS idx_equipe_membros_equipe ON equipe_membros (equipe_id);
CREATE INDEX IF NOT EXISTS idx_equipe_membros_funcionario ON equipe_membros (funcionario_id);
CREATE INDEX IF NOT EXISTS idx_os_obra ON ordens_servico (obra_id);
CREATE INDEX IF NOT EXISTS idx_os_equipe ON ordens_servico (equipe_id);
CREATE INDEX IF NOT EXISTS idx_os_status ON ordens_servico (status);
CREATE INDEX IF NOT EXISTS idx_os_mat_os ON os_materiais (os_id);
CREATE INDEX IF NOT EXISTS idx_os_mat_produto ON os_materiais (produto_id);
CREATE INDEX IF NOT EXISTS idx_os_apont_os ON os_apontamentos (os_id);
CREATE INDEX IF NOT EXISTS idx_os_apont_funcionario ON os_apontamentos (funcionario_id);
CREATE INDEX IF NOT EXISTS idx_os_hist_os ON os_historico (os_id);
CREATE INDEX IF NOT EXISTS idx_os_fotos_os ON os_fotos (os_id);
CREATE INDEX IF NOT EXISTS idx_os_checklist_itens_os ON os_checklist_itens (os_id);
CREATE INDEX IF NOT EXISTS idx_os_checklist_resp_item ON os_checklist_respostas (item_id);
CREATE INDEX IF NOT EXISTS idx_os_fotos_checklist ON os_fotos (checklist_item_id);
CREATE INDEX IF NOT EXISTS idx_os_deslig_data ON os_desligamentos (data);
CREATE INDEX IF NOT EXISTS idx_os_deslig_equipe_apoio ON os_desligamento_equipes (desligamento_id);
CREATE INDEX IF NOT EXISTS idx_os_deslig_equipe_id ON os_desligamento_equipes (equipe_id);

-- RLS: mesmo padrão dos demais módulos (service_role tem acesso pleno;
-- anon/authenticated ficam bloqueados - o frontend só fala com a FastAPI).
ALTER TABLE IF EXISTS obras           ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS equipes         ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS equipe_membros  ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS produtos        ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS ordens_servico  ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS os_materiais    ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS os_apontamentos ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS os_historico    ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS os_fotos        ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS os_checklist_modelos   ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS os_checklist_itens     ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS os_checklist_respostas ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS os_desligamentos             ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS os_desligamento_equipes      ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "service_role_full_obras" ON obras;
CREATE POLICY "service_role_full_obras" ON obras
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_equipes" ON equipes;
CREATE POLICY "service_role_full_equipes" ON equipes
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_equipe_membros" ON equipe_membros;
CREATE POLICY "service_role_full_equipe_membros" ON equipe_membros
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_produtos" ON produtos;
CREATE POLICY "service_role_full_produtos" ON produtos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_ordens_servico" ON ordens_servico;
CREATE POLICY "service_role_full_ordens_servico" ON ordens_servico
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_os_materiais" ON os_materiais;
CREATE POLICY "service_role_full_os_materiais" ON os_materiais
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_os_apontamentos" ON os_apontamentos;
CREATE POLICY "service_role_full_os_apontamentos" ON os_apontamentos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_os_historico" ON os_historico;
CREATE POLICY "service_role_full_os_historico" ON os_historico
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_os_fotos" ON os_fotos;
CREATE POLICY "service_role_full_os_fotos" ON os_fotos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_os_checklist_modelos" ON os_checklist_modelos;
CREATE POLICY "service_role_full_os_checklist_modelos" ON os_checklist_modelos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_os_checklist_itens" ON os_checklist_itens;
CREATE POLICY "service_role_full_os_checklist_itens" ON os_checklist_itens
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_os_checklist_respostas" ON os_checklist_respostas;
CREATE POLICY "service_role_full_os_checklist_respostas" ON os_checklist_respostas
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_os_desligamentos" ON os_desligamentos;
CREATE POLICY "service_role_full_os_desligamentos" ON os_desligamentos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_os_desligamento_equipes" ON os_desligamento_equipes;
CREATE POLICY "service_role_full_os_desligamento_equipes" ON os_desligamento_equipes
    FOR ALL TO service_role USING (true) WITH CHECK (true);

-- ============================================================================
-- TABELA: login_tentativas (rate limiting persistente do login)
-- Persiste os contadores do LoginRateLimiter no banco para sobreviver a
-- reinícios do servidor (comum no Render free tier) e a múltiplas instâncias.
-- `janela_inicio` guarda o timestamp (epoch seconds) do início da janela.
-- ============================================================================
CREATE TABLE IF NOT EXISTS login_tentativas (
    chave VARCHAR(255) PRIMARY KEY,
    contador INTEGER NOT NULL DEFAULT 0,
    janela_inicio DOUBLE PRECISION NOT NULL,
    atualizado_em TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE IF EXISTS login_tentativas ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "service_role_full_login_tentativas" ON login_tentativas;
CREATE POLICY "service_role_full_login_tentativas" ON login_tentativas
    FOR ALL TO service_role USING (true) WITH CHECK (true);

-- ============================================================================
-- MIGRAÇÃO: modelo de impressão da O.S (capa de campo)
-- Rode apenas uma vez no banco existente (Supabase SQL Editor) quando o
-- banco já foi criado pela versão anterior do schema. As colunas já fazem
-- parte do CREATE TABLE acima para bancos novos.
-- ============================================================================
ALTER TABLE IF EXISTS equipes ADD COLUMN IF NOT EXISTS numero VARCHAR(20);

ALTER TABLE IF EXISTS ordens_servico
    ADD COLUMN IF NOT EXISTS tipo VARCHAR(20) NOT NULL DEFAULT 'construcao',
    ADD COLUMN IF NOT EXISTS agencia VARCHAR(100),
    ADD COLUMN IF NOT EXISTS municipio VARCHAR(100),
    ADD COLUMN IF NOT EXISTS local_servico TEXT,
    ADD COLUMN IF NOT EXISTS bt_energizado BOOLEAN DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS at_energizado_bloqueio BOOLEAN DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS bloqueio BOOLEAN DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS hora_desligar TIME,
    ADD COLUMN IF NOT EXISTS hora_religar TIME,
    ADD COLUMN IF NOT EXISTS alimentador VARCHAR(100),
    ADD COLUMN IF NOT EXISTS chave VARCHAR(100),
    ADD COLUMN IF NOT EXISTS obs TEXT;

-- Restrição de valor válido para o tipo (após a coluna existir).
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ordens_servico_tipo_check') THEN
        ALTER TABLE ordens_servico DROP CONSTRAINT ordens_servico_tipo_check;
    END IF;
END $$;
ALTER TABLE IF EXISTS ordens_servico
    ADD CONSTRAINT ordens_servico_tipo_check CHECK (tipo IN ('construcao', 'manutencao', 'linha_viva'));

-- ============================================================================
-- TABELA: sync_ops (idempotência da sincronização offline / Modo Campo)
-- Registro de entrega das operações enviadas pelo tablet em POST /os/sincronizar.
-- Quando a resposta do lote se perde, o dispositivo reenvia as mesmas operações
-- com o mesmo (dispositivo, id_local); o backend devolve a resposta já gravada
-- em vez de aplicar de novo (evita duplicar material, blocos de H.H. etc.).
-- `dispositivo` é um uuid persistido no IndexedDB de cada tablet.
-- Retenção: `scripts/limpar_sync_ops.py` remove registros com mais de N dias
-- (padrão 30) — a tabela só é consultada na janela de reenvio do dia.
-- ============================================================================
CREATE TABLE IF NOT EXISTS sync_ops (
    id BIGSERIAL PRIMARY KEY,
    dispositivo TEXT NOT NULL DEFAULT '',
    id_local VARCHAR(64) NOT NULL,
    os_id BIGINT,
    tipo VARCHAR(32) NOT NULL,
    criado_em TIMESTAMP WITH TIME ZONE,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'pendente', -- pendente | processando | ok | erro
    resposta JSONB,
    erro TEXT,
    criado_servidor TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT sync_ops_dispositivo_id_local UNIQUE (dispositivo, id_local)
);

CREATE INDEX IF NOT EXISTS idx_sync_ops_os ON sync_ops (os_id, criado_servidor);

-- Dono da entrega (usuário autenticado que enviou a operação): o reenvio só
-- devolve a resposta gravada ao dono (evita vazar dados de outra equipe).
ALTER TABLE IF EXISTS sync_ops ADD COLUMN IF NOT EXISTS usuario_id INTEGER REFERENCES usuarios(id) ON DELETE SET NULL;

-- Momento em que a operação foi "reivindicada" (status processando). Um claim
-- sem conclusão (processo reiniciado/timeout da plataforma/falha ao gravar o
-- resultado) é retomado depois de alguns minutos em vez de travar o reenvio
-- para sempre com 409 "já está sendo processada".
ALTER TABLE IF EXISTS sync_ops ADD COLUMN IF NOT EXISTS processando_em TIMESTAMP WITH TIME ZONE;
UPDATE sync_ops SET processando_em = criado_servidor
    WHERE status = 'processando' AND processando_em IS NULL;

-- FK do os_id (era apenas BIGINT): com a exclusão da O.S o registro de
-- entrega órfão deixa de apontar para linha inexistente. Só é criada quando
-- não há órfãos (evita falhar o schema em produção com dados legados).
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_sync_ops_os'
    ) THEN
        IF NOT EXISTS (SELECT 1 FROM sync_ops WHERE os_id IS NOT NULL AND os_id NOT IN (SELECT id FROM ordens_servico)) THEN
            ALTER TABLE sync_ops
                ADD CONSTRAINT fk_sync_ops_os FOREIGN KEY (os_id)
                REFERENCES ordens_servico(id) ON DELETE SET NULL;
        ELSE
            RAISE NOTICE 'fk_sync_ops_os nao criada: existem linhas orfas em sync_ops.os_id. Limpe antes de re-rodar o schema.';
        END IF;
    END IF;
END $$;

ALTER TABLE IF EXISTS sync_ops ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "service_role_full_sync_ops" ON sync_ops;
CREATE POLICY "service_role_full_sync_ops" ON sync_ops
    FOR ALL TO service_role USING (true) WITH CHECK (true);

-- ============================================================================
-- ÍNDICE ÚNICO: um único cronômetro aberto por (O.S, funcionário).
-- Garante no banco o que o backend já valida em código (A2): dois plays
-- concorrentes não podem abrir dois blocos `fim IS NULL` para o mesmo par.
-- NOTA: se o banco atual já tiver blocos abertos duplicados (falha antiga),
-- feche os extras antes de aplicar este schema (UPDATE ... SET fim=now()).
-- ============================================================================
CREATE UNIQUE INDEX IF NOT EXISTS uq_os_apontamentos_aberto
    ON os_apontamentos (os_id, funcionario_id) WHERE fim IS NULL;

-- ============================================================================
-- RPCs DE AGREGAÇÃO (economia de tráfego do PostgREST)
--
-- Contadores/somas que antes exigiam baixar TODAS as linhas de os_materiais e
-- os_fotos passam a ser calculados no Postgres e devolvem apenas o agregado.
-- As funções usam security invoker (padrão): o service_role continua com
-- acesso pleno pelas policies de RLS das tabelas.
-- ============================================================================

-- Contadores de uma página de O.S: fotos e total de materiais aplicado (USC).
CREATE OR REPLACE FUNCTION os_contadores(p_os_ids INTEGER[])
RETURNS TABLE (os_id INTEGER, fotos BIGINT, materiais NUMERIC)
LANGUAGE sql STABLE
AS $$
    SELECT ids.os_id,
           COALESCE(f.fotos, 0)::BIGINT AS fotos,
           COALESCE(m.materiais, 0)::NUMERIC AS materiais
    FROM unnest(p_os_ids) AS ids(os_id)
    LEFT JOIN (
        SELECT os_id, COUNT(*) AS fotos
        FROM os_fotos
        WHERE os_id = ANY(p_os_ids)
        GROUP BY os_id
    ) f ON f.os_id = ids.os_id
    LEFT JOIN (
        SELECT os_id, SUM(quantidade_usada) AS materiais
        FROM os_materiais
        WHERE os_id = ANY(p_os_ids)
        GROUP BY os_id
    ) m ON m.os_id = ids.os_id
$$;

-- Contadores por obra da tela de gestão: total/ativas/encerradas e o total
-- aplicado por contrato (somente status que entram nos totais).
CREATE OR REPLACE FUNCTION obras_contadores(p_obra_ids INTEGER[])
RETURNS TABLE (
    obra_id INTEGER,
    os_total BIGINT,
    os_ativas BIGINT,
    os_encerradas BIGINT,
    total_construcao NUMERIC,
    total_manutencao NUMERIC,
    total_linha_viva NUMERIC
)
LANGUAGE sql STABLE
AS $$
    WITH contagens AS (
        SELECT o.obra_id,
               COUNT(*) AS os_total,
               COUNT(*) FILTER (WHERE o.status IN ('aberta', 'em_andamento')) AS os_ativas,
               COUNT(*) FILTER (WHERE o.status IN ('concluida', 'cancelada')) AS os_encerradas
        FROM ordens_servico o
        WHERE o.obra_id = ANY(p_obra_ids)
        GROUP BY o.obra_id
    ),
    totais AS (
        SELECT o.obra_id,
               SUM(CASE WHEN o.tipo = 'construcao' THEN COALESCE(mat.qtd, 0) ELSE 0 END) AS total_construcao,
               SUM(CASE WHEN o.tipo = 'manutencao' THEN COALESCE(mat.qtd, 0) ELSE 0 END) AS total_manutencao,
               SUM(CASE WHEN o.tipo = 'linha_viva' THEN COALESCE(mat.qtd, 0) ELSE 0 END) AS total_linha_viva
        FROM ordens_servico o
        LEFT JOIN (
            SELECT os_id, SUM(quantidade_usada) AS qtd
            FROM os_materiais
            GROUP BY os_id
        ) mat ON mat.os_id = o.id
        WHERE o.obra_id = ANY(p_obra_ids)
          AND o.status IN ('aberta', 'em_andamento', 'concluida')
        GROUP BY o.obra_id
    )
    SELECT c.obra_id,
           c.os_total,
           c.os_ativas,
           c.os_encerradas,
           COALESCE(t.total_construcao, 0)::NUMERIC,
           COALESCE(t.total_manutencao, 0)::NUMERIC,
           COALESCE(t.total_linha_viva, 0)::NUMERIC
    FROM contagens c
    LEFT JOIN totais t ON t.obra_id = c.obra_id
$$;

GRANT EXECUTE ON FUNCTION os_contadores(INTEGER[]) TO service_role;
GRANT EXECUTE ON FUNCTION obras_contadores(INTEGER[]) TO service_role;

-- ============================================================================
-- MÓDULO: MATERIAIS POR CLIENTE (isolado)
-- ============================================================================
-- Cadastro simples de materiais (cabo/poste/trafo) por nome de cliente.
-- O nome do cliente é texto livre: NÃO há FK para `clientes` e este módulo
-- não altera nenhuma outra tabela/rotina do sistema.

CREATE TABLE IF NOT EXISTS materiais (
    id SERIAL PRIMARY KEY,
    cliente_nome VARCHAR(255) NOT NULL,
    categoria VARCHAR(20) NOT NULL CHECK (categoria IN ('cabo', 'poste', 'trafo')),
    quantidade NUMERIC(12, 3) NOT NULL CHECK (quantidade > 0),
    descricao TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_materiais_cliente ON materiais (cliente_nome);
CREATE INDEX IF NOT EXISTS idx_materiais_categoria ON materiais (categoria);

DROP TRIGGER IF EXISTS trg_update_materiais_updated_at ON materiais;
CREATE TRIGGER trg_update_materiais_updated_at
    BEFORE UPDATE ON materiais
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

ALTER TABLE IF EXISTS materiais ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "service_role_full_materiais" ON materiais;
CREATE POLICY "service_role_full_materiais" ON materiais
    FOR ALL TO service_role USING (true) WITH CHECK (true);

-- ============================================================================
-- MÓDULO: INSPEÇÕES (checklists configuráveis, campo offline e PDF)
-- ============================================================================

-- Atividades (ex.: Segurança) — cadastro configurável pelo administrador.
CREATE TABLE IF NOT EXISTS inspecao_atividades (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(120) NOT NULL UNIQUE,
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Modelos = "Tipo de Inspeção" (checklist de uma atividade).
CREATE TABLE IF NOT EXISTS inspecao_modelos (
    id SERIAL PRIMARY KEY,
    atividade_id INTEGER NOT NULL REFERENCES inspecao_atividades(id),
    nome VARCHAR(255) NOT NULL,
    descricao TEXT,
    -- Formato das respostas do checklist:
    --   conforme_nao_conforme_na | sim_nao_na
    tipo_resposta VARCHAR(30) NOT NULL DEFAULT 'conforme_nao_conforme_na'
        CHECK (tipo_resposta IN ('conforme_nao_conforme_na', 'sim_nao_na')),
    -- Texto exibido como "Tipo de serviço" no formulário/PDF (ex.: Guindauto).
    tipo_servico VARCHAR(255),
    -- Orientação de segurança exibida como última página do PDF (opcional).
    instrucoes TEXT,
    -- Página pronta de orientações (ex.: tacografo_disco) anexada ao PDF.
    orientacoes_pdf VARCHAR(120),
    -- Filtro opcional de cargo para a tabela de assinaturas (ex.: motorista).
    -- NULL = comportamento padrão (todos os assinantes informados/equipe).
    assinatura_cargo VARCHAR(120),
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE IF EXISTS inspecao_modelos
    ADD COLUMN IF NOT EXISTS tipo_resposta VARCHAR(30) NOT NULL DEFAULT 'conforme_nao_conforme_na';
ALTER TABLE IF EXISTS inspecao_modelos
    ADD COLUMN IF NOT EXISTS tipo_servico VARCHAR(255);
ALTER TABLE IF EXISTS inspecao_modelos
    ADD COLUMN IF NOT EXISTS instrucoes TEXT;
ALTER TABLE IF EXISTS inspecao_modelos
    ADD COLUMN IF NOT EXISTS orientacoes_pdf VARCHAR(120);
ALTER TABLE IF EXISTS inspecao_modelos
    ADD COLUMN IF NOT EXISTS assinatura_cargo VARCHAR(120);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'inspecao_modelos_tipo_resposta_check'
    ) THEN
        ALTER TABLE inspecao_modelos
            ADD CONSTRAINT inspecao_modelos_tipo_resposta_check
            CHECK (tipo_resposta IN ('conforme_nao_conforme_na', 'sim_nao_na'));
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS inspecao_modelo_grupos (
    id SERIAL PRIMARY KEY,
    modelo_id INTEGER NOT NULL REFERENCES inspecao_modelos(id) ON DELETE CASCADE,
    ordem INTEGER NOT NULL DEFAULT 1,
    nome VARCHAR(255) NOT NULL,
    UNIQUE (modelo_id, ordem)
);

CREATE TABLE IF NOT EXISTS inspecao_modelo_itens (
    id SERIAL PRIMARY KEY,
    modelo_id INTEGER NOT NULL REFERENCES inspecao_modelos(id) ON DELETE CASCADE,
    grupo_id INTEGER NOT NULL REFERENCES inspecao_modelo_grupos(id) ON DELETE CASCADE,
    ordem INTEGER NOT NULL DEFAULT 1,
    classificacao VARCHAR(20) NOT NULL,
    pergunta TEXT NOT NULL,
    exige_foto BOOLEAN DEFAULT FALSE,
    ativo BOOLEAN DEFAULT TRUE,
    UNIQUE (modelo_id, classificacao)
);

-- Inspeção realizada (snapshot do formulário/modelo no momento do "Iniciar").
CREATE TABLE IF NOT EXISTS inspecoes (
    id SERIAL PRIMARY KEY,
    codigo VARCHAR(20) NOT NULL UNIQUE,
    atividade_id INTEGER REFERENCES inspecao_atividades(id) ON DELETE SET NULL,
    atividade_nome VARCHAR(120),
    modelo_id INTEGER REFERENCES inspecao_modelos(id) ON DELETE SET NULL,
    modelo_nome VARCHAR(255),
    -- Snapshot do formato de resposta e do tipo de serviço do modelo.
    tipo_resposta VARCHAR(30) NOT NULL DEFAULT 'conforme_nao_conforme_na'
        CHECK (tipo_resposta IN ('conforme_nao_conforme_na', 'sim_nao_na')),
    tipo_servico VARCHAR(255),
    -- Snapshot das orientações do modelo (última página do PDF).
    instrucoes TEXT,
    -- Snapshot da página pronta de orientações anexada ao PDF.
    orientacoes_pdf VARCHAR(120),
    -- Snapshot do filtro de cargo dos assinantes (NULL = todos).
    assinatura_cargo VARCHAR(120),
    obra_id INTEGER REFERENCES obras(id) ON DELETE SET NULL,
    -- Criador/dono no dispositivo (controle de acesso do técnico).
    usuario_id INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
    inspetor_usuario_id INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
    inspetor_nome VARCHAR(255),
    funcionario_id INTEGER REFERENCES funcionarios(id) ON DELETE SET NULL,
    funcionario_nome VARCHAR(255),
    funcionario_cargo VARCHAR(255),
    equipe_id INTEGER REFERENCES equipes(id) ON DELETE SET NULL,
    equipe_nome VARCHAR(255),
    equipe_numero VARCHAR(20),
    encarregado VARCHAR(255),
    veiculo VARCHAR(255),
    setor VARCHAR(255),
    local_inspecao TEXT,
    data_inspecao DATE,
    iniciada_em TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    finalizada_em TIMESTAMP WITH TIME ZONE,
    status VARCHAR(20) NOT NULL DEFAULT 'rascunho'
        CHECK (status IN ('rascunho', 'concluida', 'cancelada')),
    observacoes TEXT,
    cancelada_por VARCHAR(255),
    cancelada_em TIMESTAMP WITH TIME ZONE,
    motivo_cancelamento TEXT,
    -- Idempotência do Modo Campo: (dispositivo, id_local) identifica a criação.
    origem_dispositivo VARCHAR(120),
    origem_id_local VARCHAR(120),
    sincronizada_em TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_inspecoes_origem
    ON inspecoes (origem_dispositivo, origem_id_local)
    WHERE origem_id_local IS NOT NULL;

-- Itens do checklist = snapshot do modelo (histórico fiel a alterações futuras).
CREATE TABLE IF NOT EXISTS inspecao_itens (
    id SERIAL PRIMARY KEY,
    inspecao_id INTEGER NOT NULL REFERENCES inspecoes(id) ON DELETE CASCADE,
    modelo_item_id INTEGER REFERENCES inspecao_modelo_itens(id) ON DELETE SET NULL,
    origem_item_id VARCHAR(120),
    grupo_ordem INTEGER NOT NULL DEFAULT 1,
    grupo_nome VARCHAR(255),
    ordem INTEGER NOT NULL DEFAULT 1,
    classificacao VARCHAR(20) NOT NULL,
    pergunta TEXT NOT NULL,
    exige_foto BOOLEAN DEFAULT FALSE,
    UNIQUE (inspecao_id, classificacao)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_inspecao_itens_origem
    ON inspecao_itens (inspecao_id, origem_item_id)
    WHERE origem_item_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS inspecao_respostas (
    id SERIAL PRIMARY KEY,
    item_id INTEGER NOT NULL UNIQUE REFERENCES inspecao_itens(id) ON DELETE CASCADE,
    -- Aceita os dois formatos (a validação de qual usar é feita no backend,
    -- conforme o tipo_resposta da inspeção).
    resposta VARCHAR(20) NOT NULL
        CHECK (resposta IN ('conforme', 'nao_conforme', 'na', 'sim', 'nao')),
    observacao TEXT,
    respondido_por VARCHAR(255),
    geolocalizacao VARCHAR(100),
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Bancos criados antes do formato Sim/Não/N/A: amplia o CHECK sem perder dados.
ALTER TABLE IF EXISTS inspecoes
    ADD COLUMN IF NOT EXISTS tipo_resposta VARCHAR(30) NOT NULL DEFAULT 'conforme_nao_conforme_na';
ALTER TABLE IF EXISTS inspecoes
    ADD COLUMN IF NOT EXISTS tipo_servico VARCHAR(255);
ALTER TABLE IF EXISTS inspecoes
    ADD COLUMN IF NOT EXISTS instrucoes TEXT;
ALTER TABLE IF EXISTS inspecoes
    ADD COLUMN IF NOT EXISTS orientacoes_pdf VARCHAR(120);
ALTER TABLE IF EXISTS inspecoes
    ADD COLUMN IF NOT EXISTS assinatura_cargo VARCHAR(120);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'inspecoes_tipo_resposta_check'
    ) THEN
        ALTER TABLE inspecoes
            ADD CONSTRAINT inspecoes_tipo_resposta_check
            CHECK (tipo_resposta IN ('conforme_nao_conforme_na', 'sim_nao_na'));
    END IF;
END $$;

ALTER TABLE IF EXISTS inspecao_respostas
    DROP CONSTRAINT IF EXISTS inspecao_respostas_resposta_check;
ALTER TABLE IF EXISTS inspecao_respostas
    ADD CONSTRAINT inspecao_respostas_resposta_check
    CHECK (resposta IN ('conforme', 'nao_conforme', 'na', 'sim', 'nao'));

CREATE TABLE IF NOT EXISTS inspecao_fotos (
    id SERIAL PRIMARY KEY,
    inspecao_id INTEGER NOT NULL REFERENCES inspecoes(id) ON DELETE CASCADE,
    item_id INTEGER REFERENCES inspecao_itens(id) ON DELETE SET NULL,
    nome_original VARCHAR(500) NOT NULL,
    tamanho_bytes BIGINT NOT NULL,
    mime_type VARCHAR(100) NOT NULL,
    bucket_key TEXT NOT NULL UNIQUE,
    enviado_por VARCHAR(255),
    geolocalizacao VARCHAR(100),
    capturado_em TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS inspecao_assinantes (
    id SERIAL PRIMARY KEY,
    inspecao_id INTEGER NOT NULL REFERENCES inspecoes(id) ON DELETE CASCADE,
    funcionario_id INTEGER REFERENCES funcionarios(id) ON DELETE SET NULL,
    nome VARCHAR(255) NOT NULL,
    cargo VARCHAR(255),
    ordem INTEGER NOT NULL DEFAULT 1
);

-- Registro de entrega das operações offline (idempotência do /inspecoes/sincronizar).
CREATE TABLE IF NOT EXISTS inspecao_sync_ops (
    id BIGSERIAL PRIMARY KEY,
    dispositivo TEXT NOT NULL DEFAULT '',
    id_local VARCHAR(120) NOT NULL,
    inspecao_id BIGINT REFERENCES inspecoes(id) ON DELETE SET NULL,
    tipo VARCHAR(40) NOT NULL,
    criado_em TIMESTAMP WITH TIME ZONE,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'pendente',
    resposta JSONB,
    erro TEXT,
    usuario_id INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
    criado_servidor TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    processando_em TIMESTAMP WITH TIME ZONE,
    CONSTRAINT inspecao_sync_ops_dispositivo_id_local UNIQUE (dispositivo, id_local)
);

CREATE INDEX IF NOT EXISTS idx_inspecoes_obra ON inspecoes (obra_id);
CREATE INDEX IF NOT EXISTS idx_inspecoes_status_data ON inspecoes (status, data_inspecao);
CREATE INDEX IF NOT EXISTS idx_inspecoes_usuario ON inspecoes (usuario_id);
CREATE INDEX IF NOT EXISTS idx_inspecao_modelos_atividade ON inspecao_modelos (atividade_id);
CREATE INDEX IF NOT EXISTS idx_inspecao_modelo_itens_modelo ON inspecao_modelo_itens (modelo_id);
CREATE INDEX IF NOT EXISTS idx_inspecao_itens_inspecao ON inspecao_itens (inspecao_id);
CREATE INDEX IF NOT EXISTS idx_inspecao_respostas_item ON inspecao_respostas (item_id);
CREATE INDEX IF NOT EXISTS idx_inspecao_fotos_inspecao ON inspecao_fotos (inspecao_id);
CREATE INDEX IF NOT EXISTS idx_inspecao_fotos_item ON inspecao_fotos (item_id);
CREATE INDEX IF NOT EXISTS idx_inspecao_assinantes_inspecao ON inspecao_assinantes (inspecao_id);
CREATE INDEX IF NOT EXISTS idx_inspecao_sync_ops_inspecao ON inspecao_sync_ops (inspecao_id, criado_servidor);

DROP TRIGGER IF EXISTS trg_update_inspecao_atividades_updated_at ON inspecao_atividades;
CREATE TRIGGER trg_update_inspecao_atividades_updated_at
    BEFORE UPDATE ON inspecao_atividades
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_update_inspecao_modelos_updated_at ON inspecao_modelos;
CREATE TRIGGER trg_update_inspecao_modelos_updated_at
    BEFORE UPDATE ON inspecao_modelos
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_update_inspecoes_updated_at ON inspecoes;
CREATE TRIGGER trg_update_inspecoes_updated_at
    BEFORE UPDATE ON inspecoes
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

ALTER TABLE IF EXISTS inspecao_atividades ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS inspecao_modelos ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS inspecao_modelo_grupos ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS inspecao_modelo_itens ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS inspecoes ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS inspecao_itens ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS inspecao_respostas ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS inspecao_fotos ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS inspecao_assinantes ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS inspecao_sync_ops ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "service_role_full_inspecao_atividades" ON inspecao_atividades;
CREATE POLICY "service_role_full_inspecao_atividades" ON inspecao_atividades
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_inspecao_modelos" ON inspecao_modelos;
CREATE POLICY "service_role_full_inspecao_modelos" ON inspecao_modelos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_inspecao_modelo_grupos" ON inspecao_modelo_grupos;
CREATE POLICY "service_role_full_inspecao_modelo_grupos" ON inspecao_modelo_grupos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_inspecao_modelo_itens" ON inspecao_modelo_itens;
CREATE POLICY "service_role_full_inspecao_modelo_itens" ON inspecao_modelo_itens
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_inspecoes" ON inspecoes;
CREATE POLICY "service_role_full_inspecoes" ON inspecoes
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_inspecao_itens" ON inspecao_itens;
CREATE POLICY "service_role_full_inspecao_itens" ON inspecao_itens
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_inspecao_respostas" ON inspecao_respostas;
CREATE POLICY "service_role_full_inspecao_respostas" ON inspecao_respostas
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_inspecao_fotos" ON inspecao_fotos;
CREATE POLICY "service_role_full_inspecao_fotos" ON inspecao_fotos
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_inspecao_assinantes" ON inspecao_assinantes;
CREATE POLICY "service_role_full_inspecao_assinantes" ON inspecao_assinantes
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_inspecao_sync_ops" ON inspecao_sync_ops;
CREATE POLICY "service_role_full_inspecao_sync_ops" ON inspecao_sync_ops
    FOR ALL TO service_role USING (true) WITH CHECK (true);

-- Atividade inicial (idempotente).
INSERT INTO inspecao_atividades (nome) VALUES ('Segurança')
ON CONFLICT (nome) DO NOTHING;

-- Seed do modelo real usado pelo SESMT: "Inspeção de Segurança do Caminhão
-- Guindauto". Idempotente: cria apenas se ainda não existir; edições feitas
-- pela tela não são sobrescritas ao reexecutar o schema.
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
           AND nome = 'Inspeção de Segurança do Caminhão Guindauto'
         LIMIT 1;
    END IF;

    IF v_atividade_id IS NOT NULL AND v_modelo_id IS NULL THEN
    INSERT INTO inspecao_modelos
        (atividade_id, nome, descricao, tipo_resposta, tipo_servico, ativo)
    VALUES
        (v_atividade_id,
         'Inspeção de Segurança do Caminhão Guindauto',
         'Checklist do SESMT para inspeção de segurança do caminhão guindauto.',
         'sim_nao_na',
         'Guindauto',
         TRUE)
    RETURNING id INTO v_modelo_id;

    -- 1) GUINDAUTO
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 1, 'Guindauto') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1,  '1.1',  'Operador de guindauto possui certificado de treinamento e está autorizado', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2,  '1.2',  'O guindauto possui indicação de elevação de carga máxima permitida', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3,  '1.3',  'O caminhão possui calço para sustentação', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 4,  '1.4',  'O funcionamento da lança do guindauto está em condições de uso', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 5,  '1.5',  'As lanças apresentam rachaduras', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 6,  '1.6',  'Existe vazamento na bomba hidráulica', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 7,  '1.7',  'As sapatas foram estendidas e baixadas', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 8,  '1.8',  'Foram utilizados calços ao baixar as sapatas', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 9,  '1.9',  'O reservatório do óleo hidráulico está no nível correto', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 10, '1.10', 'Existe vazamento nas conexões das mangueiras', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 11, '1.11', 'As mangueiras estão em boas condições de uso', FALSE, TRUE);

    -- 2) AMARRAÇÃO
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 2, 'Amarração') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '2.1', 'Os postes foram amarrados para serem transportados', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '2.2', 'Os cabos de amarração de carga estão em condições de uso', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '2.3', 'As borrachas sobre o malhal estão em boas condições', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 4, '2.4', 'Malhal de apoio dos postes está bom, sem trincos ou desgastes na sua estrutura', FALSE, TRUE);

    -- 3) GANCHO
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 3, 'Gancho') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '3.1', 'O gancho possui trava', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '3.2', 'A trava de segurança do gancho está em condições de uso', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '3.3', 'O gancho possui desgastes, trincos', FALSE, TRUE);

    -- 4) CARROCERIA
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 4, 'Carroceria') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '4.1', 'Assoalho da carroceria está bom', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '4.2', 'Pintura, adesivos e faixas refletivas do veículo estão boas?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '4.3', 'Limpeza e organização das caixas de ferramentas', FALSE, TRUE);

    -- 5) PNEUS E RODAS
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 5, 'Pneus e Rodas') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '5.1', 'Possui triângulo, pneu estepe, macaco, chave de roda', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '5.2', 'Pneus estão em boas condições?', FALSE, TRUE);

    -- 6) VEÍCULO
    INSERT INTO inspecao_modelo_grupos (modelo_id, ordem, nome)
    VALUES (v_modelo_id, 6, 'Veículo') RETURNING id INTO v_grupo_id;
    INSERT INTO inspecao_modelo_itens
        (modelo_id, grupo_id, ordem, classificacao, pergunta, exige_foto, ativo)
    VALUES
        (v_modelo_id, v_grupo_id, 1, '6.1', 'Parte elétrica do veículo está funcionando', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 2, '6.2', 'Documento do veículo e do motorista estão em dia?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 3, '6.3', 'Tacógrafo está com aferição em dia', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 4, '6.4', 'Fechaduras das portas funcionam?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 5, '6.5', 'Sinaleiras e luzes estão funcionando?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 6, '6.6', 'Limpador de para-brisa está bom e funcionando?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 7, '6.7', 'Cinto de segurança cabine e cabine auxiliar estão bons e em condições de uso', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 8, '6.8', 'Possui calços dos pneus e sapatas, estão em condições de uso?', FALSE, TRUE),
        (v_modelo_id, v_grupo_id, 9, '6.9', 'Limpeza e organização nas cabines', FALSE, TRUE);
    END IF;
END $$;

-- Seed do modelo "Inspeção de Segurança - Disco de Tacógrafo" (SESMT).
-- Idempotente: cria apenas se ainda não existir; edições feitas pela tela não
-- são sobrescritas ao reexecutar o schema.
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

-- Seed do modelo "Inspeção de Segurança do Sistema de Escalada em Altura".
-- Idempotente: cria apenas se ainda não existir; edições feitas pela tela não
-- são sobrescritas ao reexecutar o schema.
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

-- Seed do modelo "Inspeção de Segurança do Trabalho - Construção e Manutenção".
-- Idempotente: cria apenas se ainda não existir; edições feitas pela tela não
-- são sobrescritas ao reexecutar o schema.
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

-- MODULO: CONTAS A PAGAR
--

-- Módulo Contas a Pagar: fornecedores, títulos, parcelas, baixas, recorrências,
-- histórico de auditoria e integração com comprovantes.
-- Idempotente: pode ser executado mais de uma vez sem erro.

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TABLE IF NOT EXISTS fornecedores (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(255) NOT NULL,
    cpf_cnpj VARCHAR(50),
    telefone VARCHAR(50),
    email VARCHAR(255),
    observacao TEXT,
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_fornecedores_cpf_cnpj_digitos
    ON fornecedores ((regexp_replace(COALESCE(cpf_cnpj, ''), '[^0-9]', '', 'g')))
    WHERE cpf_cnpj IS NOT NULL
      AND regexp_replace(COALESCE(cpf_cnpj, ''), '[^0-9]', '', 'g') <> '';

CREATE INDEX IF NOT EXISTS idx_fornecedores_nome ON fornecedores (nome);
CREATE INDEX IF NOT EXISTS idx_fornecedores_ativo ON fornecedores (ativo);

CREATE TABLE IF NOT EXISTS contas_pagar_recorrencias (
    id SERIAL PRIMARY KEY,
    fornecedor_id INTEGER REFERENCES fornecedores(id) ON DELETE SET NULL,
    tipo_documento VARCHAR(100) NOT NULL,
    descricao TEXT NOT NULL,
    categoria VARCHAR(100),
    valor NUMERIC(12, 2) NOT NULL DEFAULT 0,
    dia_vencimento INTEGER NOT NULL CHECK (dia_vencimento BETWEEN 1 AND 31),
    ativo BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_contas_pagar_recorrencias_ativo
    ON contas_pagar_recorrencias (ativo);

CREATE TABLE IF NOT EXISTS contas_pagar (
    id SERIAL PRIMARY KEY,
    codigo VARCHAR(20) NOT NULL UNIQUE,
    fornecedor_id INTEGER REFERENCES fornecedores(id) ON DELETE SET NULL,
    fornecedor_nome VARCHAR(255),
    cnpj VARCHAR(50),
    tipo_documento VARCHAR(100),
    numero_nf VARCHAR(100),
    data_emissao DATE,
    descricao TEXT,
    categoria VARCHAR(100),
    valor_total NUMERIC(12, 2) NOT NULL DEFAULT 0,
    desconto NUMERIC(12, 2) DEFAULT 0,
    data_vencimento DATE,
    recorrencia_id INTEGER REFERENCES contas_pagar_recorrencias(id) ON DELETE SET NULL,
    mes_referencia VARCHAR(7),
    ativo BOOLEAN DEFAULT TRUE,
    criado_por VARCHAR(255),
    atualizado_por VARCHAR(255),
    cancelado_por VARCHAR(255),
    cancelado_em TIMESTAMP WITH TIME ZONE,
    motivo_cancelamento TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Títulos novos não exigem tipo de documento (definido na baixa).
ALTER TABLE contas_pagar ALTER COLUMN tipo_documento DROP NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_contas_pagar_recorrencia_mes
    ON contas_pagar (recorrencia_id, mes_referencia)
    WHERE recorrencia_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_contas_pagar_ativo_vencimento
    ON contas_pagar (ativo, data_vencimento);
CREATE INDEX IF NOT EXISTS idx_contas_pagar_fornecedor ON contas_pagar (fornecedor_id);
CREATE INDEX IF NOT EXISTS idx_contas_pagar_categoria ON contas_pagar (categoria);
CREATE INDEX IF NOT EXISTS idx_contas_pagar_recorrencia ON contas_pagar (recorrencia_id, mes_referencia);

CREATE TABLE IF NOT EXISTS contas_pagar_parcelas (
    id SERIAL PRIMARY KEY,
    conta_id INTEGER NOT NULL REFERENCES contas_pagar(id) ON DELETE CASCADE,
    numero INTEGER NOT NULL,
    data_vencimento DATE NOT NULL,
    valor NUMERIC(12, 2) NOT NULL,
    UNIQUE (conta_id, numero)
);

CREATE INDEX IF NOT EXISTS idx_contas_pagar_parcelas_conta ON contas_pagar_parcelas (conta_id);
CREATE INDEX IF NOT EXISTS idx_contas_pagar_parcelas_vencimento ON contas_pagar_parcelas (data_vencimento);

CREATE TABLE IF NOT EXISTS contas_pagar_baixas (
    id SERIAL PRIMARY KEY,
    conta_id INTEGER NOT NULL REFERENCES contas_pagar(id) ON DELETE CASCADE,
    parcela_id INTEGER NOT NULL REFERENCES contas_pagar_parcelas(id) ON DELETE CASCADE,
    data_pagamento DATE NOT NULL,
    valor_pago NUMERIC(12, 2) NOT NULL CHECK (valor_pago > 0),
    juros NUMERIC(12, 2) DEFAULT 0,
    multa NUMERIC(12, 2) DEFAULT 0,
    desconto NUMERIC(12, 2) DEFAULT 0,
    forma_pagamento VARCHAR(50),
    tipo_documento VARCHAR(100),
    observacao TEXT,
    comprovante_id INTEGER REFERENCES comprovantes(id) ON DELETE SET NULL,
    idempotency_key VARCHAR(96),
    usuario VARCHAR(255),
    atualizado_por VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Tipo de documento do comprovante, escolhido na baixa.
ALTER TABLE contas_pagar_baixas ADD COLUMN IF NOT EXISTS tipo_documento VARCHAR(100);
-- Baixas antigas herdam o tipo do título (mantém a classificação dos comprovantes já gerados).
UPDATE contas_pagar_baixas b
   SET tipo_documento = c.tipo_documento
  FROM contas_pagar c
 WHERE b.conta_id = c.id
   AND b.tipo_documento IS NULL
   AND c.tipo_documento IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_contas_pagar_baixas_idempotency
    ON contas_pagar_baixas (idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_contas_pagar_baixas_conta ON contas_pagar_baixas (conta_id);
CREATE INDEX IF NOT EXISTS idx_contas_pagar_baixas_parcela ON contas_pagar_baixas (parcela_id);
CREATE INDEX IF NOT EXISTS idx_contas_pagar_baixas_data ON contas_pagar_baixas (data_pagamento);

CREATE TABLE IF NOT EXISTS contas_pagar_historico (
    id SERIAL PRIMARY KEY,
    conta_id INTEGER NOT NULL REFERENCES contas_pagar(id) ON DELETE CASCADE,
    acao VARCHAR(40) NOT NULL,
    detalhes TEXT,
    usuario VARCHAR(255),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_contas_pagar_historico_conta
    ON contas_pagar_historico (conta_id, created_at);

ALTER TABLE comprovantes ADD COLUMN IF NOT EXISTS conta_pagar_id INTEGER
    REFERENCES contas_pagar(id) ON DELETE SET NULL;
ALTER TABLE comprovantes ADD COLUMN IF NOT EXISTS conta_pagar_baixa_id INTEGER
    REFERENCES contas_pagar_baixas(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_comprovantes_conta_pagar ON comprovantes (conta_pagar_id);
CREATE INDEX IF NOT EXISTS idx_comprovantes_conta_pagar_baixa ON comprovantes (conta_pagar_baixa_id);

-- Vínculo opcional (rastreabilidade) entre manutenções da frota e títulos de
-- Contas a Pagar. O financeiro permanece somente em Contas a Pagar.
ALTER TABLE manutencoes ADD COLUMN IF NOT EXISTS conta_pagar_id INTEGER;
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'manutencoes_conta_pagar_id_fkey'
    ) THEN
        ALTER TABLE manutencoes
            ADD CONSTRAINT manutencoes_conta_pagar_id_fkey
            FOREIGN KEY (conta_pagar_id) REFERENCES contas_pagar(id) ON DELETE SET NULL;
    END IF;
END
$$;
CREATE INDEX IF NOT EXISTS idx_manutencao_conta_pagar ON manutencoes (conta_pagar_id);

DROP TRIGGER IF EXISTS trg_update_fornecedores_updated_at ON fornecedores;
CREATE TRIGGER trg_update_fornecedores_updated_at
    BEFORE UPDATE ON fornecedores
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_update_contas_pagar_updated_at ON contas_pagar;
CREATE TRIGGER trg_update_contas_pagar_updated_at
    BEFORE UPDATE ON contas_pagar
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_update_contas_pagar_baixas_updated_at ON contas_pagar_baixas;
CREATE TRIGGER trg_update_contas_pagar_baixas_updated_at
    BEFORE UPDATE ON contas_pagar_baixas
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

DROP TRIGGER IF EXISTS trg_update_contas_pagar_recorrencias_updated_at ON contas_pagar_recorrencias;
CREATE TRIGGER trg_update_contas_pagar_recorrencias_updated_at
    BEFORE UPDATE ON contas_pagar_recorrencias
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

ALTER TABLE IF EXISTS fornecedores ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS contas_pagar ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS contas_pagar_parcelas ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS contas_pagar_baixas ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS contas_pagar_recorrencias ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS contas_pagar_historico ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "service_role_full_fornecedores" ON fornecedores;
CREATE POLICY "service_role_full_fornecedores" ON fornecedores
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_contas_pagar" ON contas_pagar;
CREATE POLICY "service_role_full_contas_pagar" ON contas_pagar
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_contas_pagar_parcelas" ON contas_pagar_parcelas;
CREATE POLICY "service_role_full_contas_pagar_parcelas" ON contas_pagar_parcelas
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_contas_pagar_baixas" ON contas_pagar_baixas;
CREATE POLICY "service_role_full_contas_pagar_baixas" ON contas_pagar_baixas
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_contas_pagar_recorrencias" ON contas_pagar_recorrencias;
CREATE POLICY "service_role_full_contas_pagar_recorrencias" ON contas_pagar_recorrencias
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "service_role_full_contas_pagar_historico" ON contas_pagar_historico;
CREATE POLICY "service_role_full_contas_pagar_historico" ON contas_pagar_historico
    FOR ALL TO service_role USING (true) WITH CHECK (true);

CREATE OR REPLACE FUNCTION criar_baixas_com_comprovantes(p_baixas JSONB)
RETURNS TABLE (
    baixa_id INTEGER,
    comprovante_id INTEGER,
    parcela_id INTEGER,
    idempotency_key TEXT,
    existente BOOLEAN
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    item JSONB;
    v_comp JSONB;
    v_existing_id INTEGER;
    v_existing_comp INTEGER;
    v_existing_parcela INTEGER;
    v_baixa_id INTEGER;
    v_comprovante_id INTEGER;
    v_historico JSONB;
BEGIN
    FOR item IN SELECT value FROM jsonb_array_elements(COALESCE(p_baixas, '[]'::jsonb))
    LOOP
        IF (item->>'idempotency_key') IS NOT NULL AND (item->>'idempotency_key') <> '' THEN
            SELECT b.id, b.comprovante_id, b.parcela_id
              INTO v_existing_id, v_existing_comp, v_existing_parcela
              FROM contas_pagar_baixas b
             WHERE b.idempotency_key = (item->>'idempotency_key')
             LIMIT 1;
            IF v_existing_id IS NOT NULL THEN
                RETURN QUERY SELECT v_existing_id, v_existing_comp, v_existing_parcela,
                                    (item->>'idempotency_key')::TEXT, TRUE;
                CONTINUE;
            END IF;
        END IF;

        v_comp := COALESCE(item->'comprovante', '{}'::jsonb);
        v_historico := COALESCE(item->'historico', '{}'::jsonb);

        INSERT INTO contas_pagar_baixas (
            conta_id, parcela_id, data_pagamento, valor_pago, juros, multa, desconto,
            forma_pagamento, tipo_documento, observacao, idempotency_key, usuario
        ) VALUES (
            (item->>'conta_id')::INTEGER,
            (item->>'parcela_id')::INTEGER,
            (item->>'data_pagamento')::DATE,
            (item->>'valor_pago')::NUMERIC,
            COALESCE((item->>'juros')::NUMERIC, 0),
            COALESCE((item->>'multa')::NUMERIC, 0),
            COALESCE((item->>'desconto')::NUMERIC, 0),
            NULLIF(item->>'forma_pagamento', ''),
            NULLIF(item->>'tipo_documento', ''),
            NULLIF(item->>'observacao', ''),
            NULLIF(item->>'idempotency_key', ''),
            NULLIF(item->>'usuario', '')
        ) RETURNING id INTO v_baixa_id;

        INSERT INTO comprovantes (
            tipo_documento, numero_nf, data_emissao, nome, cnpj,
            data_pagamento, data_vencimento, descricao, forma_pagamento,
            valor_total, valor_pago, valor_juros, valor_liquido,
            conta_pagar_id, conta_pagar_baixa_id
        ) VALUES (
            v_comp->>'tipo_documento',
            NULLIF(v_comp->>'numero_nf', ''),
            NULLIF(v_comp->>'data_emissao', '')::DATE,
            NULLIF(v_comp->>'nome', ''),
            NULLIF(v_comp->>'cnpj', ''),
            NULLIF(v_comp->>'data_pagamento', '')::DATE,
            NULLIF(v_comp->>'data_vencimento', '')::DATE,
            NULLIF(v_comp->>'descricao', ''),
            NULLIF(v_comp->>'forma_pagamento', ''),
            COALESCE((v_comp->>'valor_total')::NUMERIC, 0),
            COALESCE((v_comp->>'valor_pago')::NUMERIC, 0),
            COALESCE((v_comp->>'valor_juros')::NUMERIC, 0),
            COALESCE((v_comp->>'valor_liquido')::NUMERIC, 0),
            (item->>'conta_id')::INTEGER,
            v_baixa_id
        ) RETURNING id INTO v_comprovante_id;

        UPDATE contas_pagar_baixas
           SET comprovante_id = v_comprovante_id
         WHERE id = v_baixa_id;

        IF v_historico ? 'acao' THEN
            INSERT INTO contas_pagar_historico (conta_id, acao, detalhes, usuario)
            VALUES (
                (item->>'conta_id')::INTEGER,
                COALESCE(v_historico->>'acao', 'baixa'),
                v_historico->>'detalhes',
                v_historico->>'usuario'
            );
        END IF;

        RETURN QUERY SELECT v_baixa_id, v_comprovante_id, (item->>'parcela_id')::INTEGER,
                            (item->>'idempotency_key')::TEXT, FALSE;
    END LOOP;
END;
$$;

GRANT EXECUTE ON FUNCTION criar_baixas_com_comprovantes(JSONB) TO service_role;
