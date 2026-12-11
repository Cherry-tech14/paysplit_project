CREATE TABLE notifications (
    id TEXT PRIMARY KEY NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    split_id TEXT REFERENCES transactions(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    read_at TEXT,
    email_sent_at TEXT,
    email_after INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX user_notifications ON notifications(user_id, created_at DESC);
CREATE INDEX notification_email_queue ON notifications(email_after) WHERE email_sent_at IS NULL;
