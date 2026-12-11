CREATE TABLE audit_events (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    related_id TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX user_audit_events ON audit_events(user_id, id);
