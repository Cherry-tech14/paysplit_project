ALTER TABLE salary_accounts ADD COLUMN integration TEXT NOT NULL DEFAULT 'paystack';
UPDATE salary_accounts SET integration = provider;
ALTER TABLE salary_payins ADD COLUMN integration TEXT NOT NULL DEFAULT 'paystack';
UPDATE salary_payins SET integration = provider;

ALTER TABLE beneficiaries ADD COLUMN payout_account_number TEXT;
ALTER TABLE beneficiaries ADD COLUMN payout_account_name TEXT;
ALTER TABLE beneficiaries ADD COLUMN payout_bank_code TEXT;

ALTER TABLE payouts ADD COLUMN bank_code TEXT;
ALTER TABLE payouts ADD COLUMN account_number TEXT;
ALTER TABLE payouts ADD COLUMN account_name TEXT;
ALTER TABLE payouts ADD COLUMN provider TEXT;
