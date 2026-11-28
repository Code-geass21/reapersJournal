-- Remove unused default Forex pairs so admins only keep pairs they explicitly add.
-- Any default pair already referenced by historical trades is preserved and can be
-- archived safely via Settings -> Instruments.
DELETE FROM instruments
WHERE market_code = 'FOREX'
  AND symbol IN (
      'EUR/USD', 'GBP/USD', 'USD/JPY', 'USD/CHF',
      'AUD/USD', 'USD/CAD', 'NZD/USD'
  )
  AND NOT EXISTS (
      SELECT 1 FROM trades t WHERE t.instrument_id = instruments.id
  );
