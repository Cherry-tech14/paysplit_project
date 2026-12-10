-- Older hosted approvals record completion alone. Keep that history and require fresh evidence for both checks.
CREATE TABLE kyc_checks (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    workflow TEXT NOT NULL,
    reference TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'declined', 'incomplete')),
    identity_passed INTEGER NOT NULL DEFAULT 0 CHECK (identity_passed IN (0, 1)),
    liveness_passed INTEGER NOT NULL DEFAULT 0 CHECK (liveness_passed IN (0, 1)),
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, provider, workflow),
    UNIQUE (provider, reference),
    CHECK (status <> 'approved' OR (identity_passed = 1 AND liveness_passed = 1))
);
