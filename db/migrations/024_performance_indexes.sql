-- Secondary indexes for high-frequency queries (trades, dashboard, logs, alerts, attachments)
CREATE INDEX IF NOT EXISTS idx_trades_user_opened
    ON trades (user_id, opened_at DESC);

CREATE INDEX IF NOT EXISTS idx_trades_user_status_closed
    ON trades (user_id, status, closed_at DESC);

CREATE INDEX IF NOT EXISTS idx_trades_strategy_status
    ON trades (strategy_id, status);

CREATE INDEX IF NOT EXISTS idx_trade_executions_trade_type
    ON trade_executions (trade_id, execution_type, executed_at);

CREATE INDEX IF NOT EXISTS idx_trade_condition_checks_trade
    ON trade_condition_checks (trade_id);

CREATE INDEX IF NOT EXISTS idx_strategy_deposits_strategy_date
    ON strategy_deposits (strategy_id, date);

CREATE INDEX IF NOT EXISTS idx_strategy_rules_strategy
    ON strategy_rules (strategy_id);

CREATE INDEX IF NOT EXISTS idx_alerts_user_active
    ON alerts (user_id, created_at DESC)
    WHERE superseded = FALSE AND status IN ('new', 'seen');

CREATE INDEX IF NOT EXISTS idx_app_logs_user_ts
    ON app_logs (user_id, ts DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_app_logs_entity_ts
    ON app_logs (entity_type, ts DESC);

CREATE INDEX IF NOT EXISTS idx_attachments_owner
    ON attachments (owner_type, owner_id);

CREATE INDEX IF NOT EXISTS idx_price_cache_symbol_fetched
    ON price_cache (provider_symbol, fetched_at DESC);
