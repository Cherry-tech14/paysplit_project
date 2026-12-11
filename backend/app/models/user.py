import secrets
import time

from ..security import new_id, token_hash


SESSION_LIFETIME = 7 * 24 * 60 * 60


def by_email(db, email):
    return db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def create(db, name, email, password):
    uid = new_id()
    db.execute(
        "INSERT INTO users(id, name, email, password_hash) VALUES (?, ?, ?, ?)",
        (uid, name, email, password),
    )
    return db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def public(row):
    return {key: row[key] for key in ("id", "name", "email")}


def start_session(db, user):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
    db.execute("INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?, ?, ?)",
               (token_hash(token), user["id"], now + SESSION_LIFETIME))
    return {"token": token, "user": public(user)}


def session_user(db, token):
    return db.execute(
        """SELECT u.* FROM users u JOIN sessions s ON s.user_id = u.id
           WHERE s.token_hash = ? AND s.expires_at > ?""",
        (token_hash(token), int(time.time())),
    ).fetchone()


def end_session(db, token):
    db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))


def identity_deleted(db, subject):
    return db.execute(
        "SELECT 1 FROM deleted_auth_identities WHERE subject_hash = ?", (token_hash(subject),)
    ).fetchone() is not None


def delete_account(db, uid):
    """Purge the account inside the caller's write transaction."""
    identity = db.execute("SELECT subject FROM auth_identities WHERE user_id = ?", (uid,)).fetchone()
    if identity:
        db.execute("INSERT OR IGNORE INTO deleted_auth_identities(subject_hash) VALUES (?)",
                   (token_hash(identity["subject"]),))
    for table in ("payouts", "allocation_types"):
        db.execute(
            "DELETE FROM " + table + " WHERE transaction_id IN (SELECT id FROM transactions WHERE user_id = ?)",
            (uid,),
        )
    for table in ("salary_split_jobs", "checkout_intents", "kyc_requests", "rules",
                  "beneficiaries", "transactions", "auth_identities"):
        db.execute("DELETE FROM " + table + " WHERE user_id = ?", (uid,))
    # SQLite cascades the profile removal to sessions and kyc_checks.
    db.execute("DELETE FROM users WHERE id = ?", (uid,))
