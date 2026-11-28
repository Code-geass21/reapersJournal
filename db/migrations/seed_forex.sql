-- Insert the Forex market (instruments are added manually via Settings -> Instruments)
INSERT INTO markets (code, name, is_enabled)
VALUES ('FOREX', 'Foreign Exchange', TRUE)
ON CONFLICT (code) DO NOTHING;
