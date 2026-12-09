import secrets

from ..security import new_id, token_hash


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
    db.execute("INSERT INTO sessions VALUES (?, ?)", (token_hash(token), user["id"]))
    return {"token": token, "user": public(user)}


def session_user(db, token):
    return db.execute(
        "SELECT u.* FROM users u JOIN sessions s ON s.user_id = u.id WHERE s.token_hash = ?",
        (token_hash(token),),
    ).fetchone()


def end_session(db, token):
    db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
