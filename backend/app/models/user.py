import secrets
import time

from ..security import new_id, token_hash
from ..validation import timestamp


SESSION_LIFETIME = 7 * 24 * 60 * 60


def by_email(db, email):
    return db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def create(db, name, email, password, *, first_name="", last_name="", verified=True, role="member"):
    uid = new_id()
    db.execute(
        """INSERT INTO users(id, name, email, password_hash, first_name, last_name, email_verified, role)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (uid, name, email, password, first_name, last_name, verified, role),
    )
    return db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def public(row):
    return {key: row[key] for key in ("id", "name", "email")}


def onboarding(row):
    return {"firstName": row["first_name"], "lastName": row["last_name"], "country": row["country"],
            "phone": row["phone"], "salaryDay": row["salary_day"], "emailVerified": bool(row["email_verified"]),
            "emailNotifications": bool(row["email_notifications"]), "role": row["role"]}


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
           WHERE s.token_hash = ? AND s.expires_at > ? AND u.email_verified = 1 AND u.closed_at IS NULL""",
        (token_hash(token), int(time.time())),
    ).fetchone()


def end_session(db, token):
    db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))


def identity_deleted(db, subject):
    return db.execute(
        "SELECT 1 FROM deleted_auth_identities WHERE subject_hash = ?", (token_hash(subject),)
    ).fetchone() is not None


def revoke_identity(db, uid):
    identity = db.execute("SELECT subject FROM auth_identities WHERE user_id = ?", (uid,)).fetchone()
    if identity:
        db.execute("INSERT OR IGNORE INTO deleted_auth_identities(subject_hash) VALUES (?)",
                   (token_hash(identity["subject"]),))
        db.execute("DELETE FROM auth_identities WHERE user_id = ?", (uid,))


def close_account(db, uid):
    revoke_identity(db, uid)
    for table in ("sessions", "auth_challenges", "notifications", "kyc_checks", "kyc_requests"):
        db.execute("DELETE FROM " + table + " WHERE user_id = ?", (uid,))
    db.execute("UPDATE rules SET active = 0 WHERE user_id = ?", (uid,))
    db.execute("""UPDATE users SET closed_at = ?, name = 'Closed account', email = ?, first_name = '', last_name = '',
                  identity_method = NULL, phone = NULL, kyc = 0, email_verified = 0, password_hash = 'closed'
                  WHERE id = ?""", (timestamp(), "closed-" + uid + "@paysplit.invalid", uid))


def delete_account(db, uid):
    """Purge an account in the legacy demonstration mode."""
    revoke_identity(db, uid)
    for table in ("payouts", "allocation_types"):
        db.execute(
            "DELETE FROM " + table + " WHERE transaction_id IN (SELECT id FROM transactions WHERE user_id = ?)",
            (uid,),
        )
    for table in ("admin_salary_runs", "salary_payins", "salary_split_jobs", "checkout_intents", "kyc_requests", "rules",
                  "beneficiaries", "transactions", "auth_identities"):
        db.execute("DELETE FROM " + table + " WHERE user_id = ?", (uid,))
    # SQLite cascades the profile removal to sessions and kyc_checks.
    db.execute("DELETE FROM users WHERE id = ?", (uid,))
