-- Store DST-aware Forex session on every trade
ALTER TABLE trades
    ADD COLUMN IF NOT EXISTS forex_session VARCHAR(30);

-- Backfill existing trades with exact DST-aware session based on opened_at
UPDATE trades
SET forex_session = CASE
    WHEN EXTRACT(HOUR FROM opened_at AT TIME ZONE 'Europe/London') >= 8
     AND EXTRACT(HOUR FROM opened_at AT TIME ZONE 'Europe/London') < 17
     AND EXTRACT(HOUR FROM opened_at AT TIME ZONE 'America/New_York') >= 8
     AND EXTRACT(HOUR FROM opened_at AT TIME ZONE 'America/New_York') < 17
        THEN 'London_NY_Overlap'
    WHEN EXTRACT(HOUR FROM opened_at AT TIME ZONE 'Europe/London') >= 8
     AND EXTRACT(HOUR FROM opened_at AT TIME ZONE 'Europe/London') < 17
        THEN 'London'
    WHEN EXTRACT(HOUR FROM opened_at AT TIME ZONE 'America/New_York') >= 8
     AND EXTRACT(HOUR FROM opened_at AT TIME ZONE 'America/New_York') < 17
        THEN 'New_York'
    WHEN EXTRACT(HOUR FROM opened_at AT TIME ZONE 'Asia/Tokyo') >= 9
     AND EXTRACT(HOUR FROM opened_at AT TIME ZONE 'Asia/Tokyo') < 18
        THEN 'Tokyo'
    ELSE 'Sydney'
END
WHERE forex_session IS NULL AND opened_at IS NOT NULL;
