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
