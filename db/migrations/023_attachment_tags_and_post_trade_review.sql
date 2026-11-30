-- Tag trade screenshots by lifecycle stage (Analysis, Entry, SL, TP, etc.) + optional caption
ALTER TABLE attachments
    ADD COLUMN IF NOT EXISTS tag VARCHAR(50),
    ADD COLUMN IF NOT EXISTS caption TEXT;

-- Structured post-trade review fields for data-driven performance analysis
ALTER TABLE trades
    ADD COLUMN IF NOT EXISTS post_trade_reason VARCHAR(80),
    ADD COLUMN IF NOT EXISTS post_trade_review JSONB NOT NULL DEFAULT '{}'::jsonb;
