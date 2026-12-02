-- Move legacy/bulk-imported trade fees into commission so Dashboard, TradeDetail, and TradeForm display them
UPDATE trades
SET commission = COALESCE(commission, 0) + fees,
    fees = 0
WHERE fees IS NOT NULL AND fees > 0;
