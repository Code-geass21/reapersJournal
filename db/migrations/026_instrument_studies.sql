-- Instrument Behaviour & Character Studies (unlimited typed studies + observations per pair)
CREATE TABLE IF NOT EXISTS instrument_studies (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    instrument_id INTEGER NOT NULL REFERENCES instruments(id) ON DELETE RESTRICT,
    name VARCHAR(150) NOT NULL,
    category VARCHAR(60) DEFAULT 'Custom',
    description TEXT,
    timeframes TEXT[] NOT NULL DEFAULT '{}',
    primary_metric JSONB NOT NULL DEFAULT '{"label": "Value", "data_type": "number"}'::jsonb,
    extra_fields JSONB NOT NULL DEFAULT '[]'::jsonb,
    conclusions TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS study_samples (
    id SERIAL PRIMARY KEY,
    study_id INTEGER NOT NULL REFERENCES instrument_studies(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    observed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    timeframe VARCHAR(20) NOT NULL DEFAULT 'H1',
    forex_session VARCHAR(30),
    market_regime VARCHAR(40),
    primary_value TEXT NOT NULL,
    primary_numeric NUMERIC(18, 6),
    extra_values JSONB NOT NULL DEFAULT '{}'::jsonb,
    notes TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_instrument_studies_user_inst
    ON instrument_studies (user_id, instrument_id);

CREATE INDEX IF NOT EXISTS idx_study_samples_study_observed
    ON study_samples (study_id, observed_at DESC);

CREATE INDEX IF NOT EXISTS idx_study_samples_user
    ON study_samples (user_id);

-- Reuse existing audit & updated_at trigger functions from migrations 011/012
DROP TRIGGER IF EXISTS audit_instrument_studies ON instrument_studies;
CREATE TRIGGER audit_instrument_studies
    AFTER INSERT OR UPDATE OR DELETE ON instrument_studies
    FOR EACH ROW EXECUTE FUNCTION log_audit_event();

DROP TRIGGER IF EXISTS update_studies_modtime ON instrument_studies;
CREATE TRIGGER update_studies_modtime
    BEFORE UPDATE ON instrument_studies
    FOR EACH ROW EXECUTE FUNCTION update_modified_column();
