ALTER TABLE checkout_intents ADD COLUMN provider TEXT NOT NULL DEFAULT 'paystack';

UPDATE payouts
SET provider = CASE
    WHEN recipient_code = 'HEPAID' OR account_number IS NOT NULL THEN 'hepaid'
    ELSE 'paystack'
END
WHERE provider IS NULL;
