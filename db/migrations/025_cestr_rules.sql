-- Persist the observed value/choice/word for each CESTR strategy rule check
ALTER TABLE trade_condition_checks
    ADD COLUMN IF NOT EXISTS actual_value TEXT;
