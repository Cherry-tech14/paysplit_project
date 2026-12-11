ALTER TABLE beneficiaries ADD COLUMN paystack_recipient_code TEXT;

CREATE TABLE payouts (
    transaction_id TEXT PRIMARY KEY REFERENCES transactions(id),
    reference TEXT NOT NULL UNIQUE,
    recipient_code TEXT NOT NULL,
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    submitted INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    lease_until TEXT
);

CREATE UNIQUE INDEX one_refund_per_payout ON transactions(reference) WHERE type = 'refund';
