CREATE TABLE kyc_requests (
    user_id TEXT PRIMARY KEY REFERENCES users(id), nonce TEXT NOT NULL UNIQUE,
    provider_reference TEXT UNIQUE, verified INTEGER NOT NULL DEFAULT 0
);
