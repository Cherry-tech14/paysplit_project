ALTER TABLE checkout_intents ADD COLUMN salary_cycle TEXT;

CREATE TABLE salary_split_jobs (
    user_id TEXT NOT NULL REFERENCES users(id),
    cycle TEXT NOT NULL,
    reference TEXT NOT NULL REFERENCES checkout_intents(reference),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    last_error TEXT,
    PRIMARY KEY (user_id, cycle)
);
