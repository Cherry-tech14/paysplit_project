ALTER TABLE users ADD COLUMN first_name TEXT NOT NULL DEFAULT '';
ALTER TABLE users ADD COLUMN last_name TEXT NOT NULL DEFAULT '';
ALTER TABLE users ADD COLUMN country TEXT;
ALTER TABLE users ADD COLUMN phone TEXT;
ALTER TABLE users ADD COLUMN salary_day INTEGER CHECK (salary_day BETWEEN 1 AND 31);
ALTER TABLE users ADD COLUMN email_notifications INTEGER NOT NULL DEFAULT 1 CHECK (email_notifications IN (0, 1));
ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 1 CHECK (email_verified IN (0, 1));
ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin'));

CREATE TABLE auth_challenges (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL CHECK (purpose IN ('email', 'password')),
    digest TEXT NOT NULL UNIQUE,
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, purpose)
);

ALTER TABLE beneficiaries ADD COLUMN category TEXT NOT NULL DEFAULT 'Other';

CREATE TABLE wallets (
    id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    target_minor INTEGER CHECK (target_minor IS NULL OR target_minor > 0),
    ledger_account TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, ledger_account)
);

INSERT INTO wallets(id, user_id, name, category, ledger_account, created_at)
SELECT 'savings-' || user_id, user_id, 'Savings', 'Savings', 'savings', created_at FROM savings_wallets;
DROP TABLE savings_wallets;

ALTER TABLE rules ADD COLUMN wallet_id TEXT REFERENCES wallets(id);
ALTER TABLE rules ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1));
UPDATE rules SET wallet_id = 'savings-' || user_id WHERE type = 'savings';
UPDATE rules SET archived = 1, active = 0 WHERE EXISTS (
    SELECT 1 FROM rules AS other WHERE other.user_id = rules.user_id
    AND (other.beneficiary_id = rules.beneficiary_id OR other.wallet_id = rules.wallet_id)
    AND (other.priority, other.rowid) < (rules.priority, rules.rowid)
);
CREATE UNIQUE INDEX one_rule_per_beneficiary ON rules(user_id, beneficiary_id)
    WHERE beneficiary_id IS NOT NULL AND archived = 0;
CREATE UNIQUE INDEX one_rule_per_wallet ON rules(user_id, wallet_id)
    WHERE wallet_id IS NOT NULL AND archived = 0;

ALTER TABLE transactions ADD COLUMN requested_minor INTEGER CHECK (requested_minor IS NULL OR requested_minor >= 0);
ALTER TABLE transactions ADD COLUMN outcome TEXT;
CREATE TRIGGER ledger_allocation_immutable
BEFORE UPDATE OF requested_minor, outcome ON transactions
BEGIN
    SELECT RAISE(ABORT, 'Ledger allocations are immutable');
END;
CREATE INDEX ledger_user_accounts ON transactions(user_id, debit_account, credit_account);
CREATE UNIQUE INDEX one_wallet_return_per_reference ON transactions(user_id, reference)
    WHERE type = 'wallet_return';

CREATE TABLE salary_accounts (
    user_id TEXT PRIMARY KEY NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK (provider IN ('demo', 'paystack')),
    customer_code TEXT,
    provider_account_id TEXT,
    account_number TEXT,
    account_name TEXT,
    bank TEXT,
    provision_lease TEXT,
    UNIQUE (provider, provider_account_id),
    UNIQUE (provider, customer_code, account_number),
    UNIQUE (provider, bank, account_number)
);

CREATE TABLE salary_payins (
    transaction_id TEXT PRIMARY KEY NOT NULL REFERENCES transactions(id),
    user_id TEXT NOT NULL REFERENCES salary_accounts(user_id),
    provider TEXT NOT NULL CHECK (provider IN ('demo', 'paystack')),
    reference TEXT NOT NULL,
    cycle TEXT NOT NULL,
    eligible INTEGER NOT NULL CHECK (eligible IN (0, 1)),
    split_id TEXT UNIQUE REFERENCES transactions(id),
    last_error TEXT,
    UNIQUE (provider, reference)
);
CREATE UNIQUE INDEX one_eligible_salary_per_cycle ON salary_payins(user_id, cycle) WHERE eligible = 1;
CREATE INDEX queued_salary_payins ON salary_payins(user_id, cycle) WHERE eligible = 1 AND split_id IS NULL;
