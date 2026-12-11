ALTER TABLE sessions ADD COLUMN expires_at INTEGER NOT NULL DEFAULT 0;
UPDATE sessions SET expires_at = CAST(strftime('%s', 'now') AS INTEGER) + 604800;
CREATE INDEX session_expirations ON sessions(expires_at);

ALTER TABLE payouts ADD COLUMN attempted INTEGER NOT NULL DEFAULT 0 CHECK (attempted IN (0, 1));
-- An older process may have sent a payout before recording the response.
UPDATE payouts SET attempted = 1;
