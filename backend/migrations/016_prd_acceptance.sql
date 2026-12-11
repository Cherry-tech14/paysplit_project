ALTER TABLE users ADD COLUMN closed_at TEXT;
ALTER TABLE users ADD COLUMN identity_method TEXT;
ALTER TABLE auth_challenges ADD COLUMN issued_at INTEGER NOT NULL DEFAULT 0;
ALTER TABLE kyc_checks ADD COLUMN review_state TEXT;

ALTER TABLE wallets ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE beneficiaries ADD COLUMN account_name TEXT;
ALTER TABLE beneficiaries ADD COLUMN bank_code TEXT;
ALTER TABLE beneficiaries ADD COLUMN narration TEXT NOT NULL DEFAULT '';
ALTER TABLE beneficiaries ADD COLUMN created_at TEXT;
ALTER TABLE payouts ADD COLUMN narration TEXT NOT NULL DEFAULT '';

ALTER TABLE rules ADD COLUMN activated_at TEXT;
UPDATE rules SET active = 0 WHERE active = 1 AND NOT EXISTS (
    SELECT 1 FROM users u WHERE u.id = rules.user_id AND (u.kyc = 1 OR EXISTS (
        SELECT 1 FROM kyc_checks k WHERE k.user_id = u.id AND k.status = 'approved'
    ))
);
UPDATE rules SET activated_at = strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now') WHERE active = 1 AND archived = 0;

ALTER TABLE transactions ADD COLUMN wallet_id TEXT;
ALTER TABLE transactions ADD COLUMN beneficiary_id TEXT;
ALTER TABLE transactions ADD COLUMN rule_id TEXT;
ALTER TABLE transactions ADD COLUMN rule_priority INTEGER;
ALTER TABLE transactions ADD COLUMN destination_category TEXT;
ALTER TABLE transactions ADD COLUMN available_minor INTEGER CHECK (available_minor IS NULL OR available_minor >= 0);
ALTER TABLE transactions ADD COLUMN fee_minor INTEGER CHECK (fee_minor IS NULL OR fee_minor >= 0);

UPDATE transactions SET wallet_id = CASE WHEN type = 'wallet_return' THEN substr(debit_account, 8)
                                       ELSE substr(credit_account, 8) END
WHERE (type = 'wallet_return' AND debit_account LIKE 'wallet:%')
   OR (type = 'transfer' AND credit_account LIKE 'wallet:%');
UPDATE transactions SET wallet_id = 'savings-' || user_id
WHERE (type = 'wallet_return' AND debit_account = 'savings') OR (type = 'transfer' AND credit_account = 'savings');

CREATE TRIGGER ledger_context_immutable
BEFORE UPDATE OF wallet_id, beneficiary_id, rule_id, rule_priority, destination_category, available_minor, fee_minor ON transactions
BEGIN
    SELECT RAISE(ABORT, 'Ledger transaction details are immutable');
END;
CREATE INDEX transaction_wallet_history ON transactions(user_id, wallet_id, created_at);
CREATE INDEX transaction_beneficiary_history ON transactions(user_id, beneficiary_id, created_at);
CREATE INDEX transaction_rule_history ON transactions(user_id, rule_id, created_at);
CREATE INDEX transaction_split_entries ON transactions(split_id, type);

ALTER TABLE salary_accounts ADD COLUMN provision_error TEXT;
ALTER TABLE salary_accounts ADD COLUMN provision_retry_after INTEGER NOT NULL DEFAULT 0;

CREATE TABLE admin_salary_runs (
    id TEXT PRIMARY KEY NOT NULL,
    admin_id TEXT NOT NULL REFERENCES users(id),
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    submitted_at TEXT NOT NULL,
    payment_id TEXT NOT NULL UNIQUE REFERENCES salary_payins(transaction_id),
    provider_reference TEXT NOT NULL UNIQUE
);

ALTER TABLE notifications ADD COLUMN required_email INTEGER NOT NULL DEFAULT 0 CHECK (required_email IN (0, 1));
UPDATE notifications SET required_email = 1 WHERE id LIKE 'login-%';
