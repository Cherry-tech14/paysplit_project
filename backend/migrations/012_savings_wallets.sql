CREATE TABLE savings_wallets (
    user_id TEXT PRIMARY KEY NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);

INSERT INTO savings_wallets(user_id, created_at)
SELECT id, strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now') FROM users
WHERE EXISTS (SELECT 1 FROM rules WHERE user_id = users.id AND type = 'savings')
   OR EXISTS (SELECT 1 FROM transactions WHERE user_id = users.id AND credit_account = 'savings');
