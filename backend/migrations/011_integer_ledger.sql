ALTER TABLE transactions ADD COLUMN amount_minor INTEGER NOT NULL DEFAULT 0 CHECK (typeof(amount_minor) = 'integer');
ALTER TABLE transactions ADD COLUMN debit_account TEXT NOT NULL DEFAULT 'salary_source';
ALTER TABLE transactions ADD COLUMN credit_account TEXT NOT NULL DEFAULT 'collection' CHECK (debit_account <> credit_account);

UPDATE transactions SET amount_minor = CAST(ROUND(amount * 100) AS INTEGER),
    debit_account = CASE type
        WHEN 'payin' THEN 'salary_source' WHEN 'split' THEN 'collection'
        WHEN 'transfer' THEN 'split_clearing' WHEN 'refund' THEN 'beneficiary_allocations'
        ELSE 'adjustments' END,
    credit_account = CASE type
        WHEN 'payin' THEN 'collection' WHEN 'split' THEN 'split_clearing'
        WHEN 'transfer' THEN CASE WHEN EXISTS (
            SELECT 1 FROM allocation_types WHERE transaction_id = transactions.id AND rule_type = 'savings'
        ) THEN 'savings' ELSE 'beneficiary_allocations' END
        WHEN 'refund' THEN 'collection' ELSE 'other_activity' END;

ALTER TABLE transactions DROP COLUMN amount;

ALTER TABLE rules ADD COLUMN value_minor INTEGER NOT NULL DEFAULT 0 CHECK (typeof(value_minor) = 'integer');
UPDATE rules SET value_minor = CAST(ROUND(value * 100) AS INTEGER);
ALTER TABLE rules DROP COLUMN value;

CREATE VIEW ledger_postings AS
    SELECT id AS transaction_id, user_id, debit_account AS account, -ABS(amount_minor) AS amount_minor FROM transactions
    UNION ALL
    SELECT id AS transaction_id, user_id, credit_account AS account, ABS(amount_minor) AS amount_minor FROM transactions;

CREATE TRIGGER ledger_movement_immutable
BEFORE UPDATE OF id, user_id, reference, split_cycle, split_id, type, description, destination,
                 created_at, amount_minor, debit_account, credit_account ON transactions
BEGIN
    SELECT RAISE(ABORT, 'Ledger movements are immutable');
END;
