-- Add structured risk & trading-psychology guardrails per strategy
ALTER TABLE strategies
ADD COLUMN IF NOT EXISTS risk_config JSONB NOT NULL DEFAULT '{}'::jsonb;
