-- Vínculo opcional (apenas rastreabilidade) entre manutenções da frota e
-- títulos de Contas a Pagar. O controle financeiro permanece exclusivamente
-- em Contas a Pagar; a manutenção é registro informativo.
-- Idempotente: pode ser executado mais de uma vez sem erro.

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

CREATE INDEX IF NOT EXISTS idx_manutencao_conta_pagar
    ON manutencoes (conta_pagar_id);
