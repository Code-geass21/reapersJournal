-- Add itemized trading cost tracking (commission, spread in pips/USD, and signed swap ledger)
ALTER TABLE trades
    ADD COLUMN IF NOT EXISTS commission NUMERIC(15, 2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS spread_value NUMERIC(15, 5),
    ADD COLUMN IF NOT EXISTS spread_unit VARCHAR(10) NOT NULL DEFAULT 'pips',
    ADD COLUMN IF NOT EXISTS spread_usd NUMERIC(15, 2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS deduct_spread BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS swap NUMERIC(15, 2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS swap_entries JSONB NOT NULL DEFAULT '[]'::jsonb;
