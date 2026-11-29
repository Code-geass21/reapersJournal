-- Add per-strategy broker, account, support & reliability metadata + encrypted broker password
ALTER TABLE strategies
    ADD COLUMN IF NOT EXISTS broker_details JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS broker_password_enc TEXT;
