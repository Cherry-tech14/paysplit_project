CREATE TABLE allocation_types (
    transaction_id TEXT PRIMARY KEY REFERENCES transactions(id), rule_type TEXT NOT NULL
);
-- Older transfers only recorded the rule's name and destination. Classify
-- entries when all matching rules agree, and leave unknown entries unclassified.
INSERT INTO allocation_types(transaction_id, rule_type)
SELECT t.id, MIN(r.type) FROM transactions t
JOIN rules r ON r.user_id = t.user_id AND r.name = t.description AND r.destination = t.destination
WHERE t.type = 'transfer' GROUP BY t.id HAVING COUNT(DISTINCT r.type) = 1;
CREATE TABLE auth_identities (
    subject TEXT PRIMARY KEY, user_id TEXT NOT NULL UNIQUE REFERENCES users(id)
);
CREATE TABLE checkout_intents (
    reference TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), amount_minor INTEGER NOT NULL
);
CREATE INDEX user_transactions ON transactions(user_id, created_at);
