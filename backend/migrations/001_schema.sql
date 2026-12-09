CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL, kyc INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS beneficiaries (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL, bank TEXT NOT NULL, account TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rules (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), name TEXT NOT NULL,
    type TEXT NOT NULL, value REAL NOT NULL, destination TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), reference TEXT,
    split_cycle TEXT, split_id TEXT, type TEXT NOT NULL, description TEXT NOT NULL,
    destination TEXT, amount REAL NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_split_per_cycle ON transactions(user_id, split_cycle)
    WHERE type = 'split' AND split_cycle IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS unique_payin_reference ON transactions(user_id, reference)
    WHERE type = 'payin' AND reference IS NOT NULL;
