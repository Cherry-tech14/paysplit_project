from .database import transaction
from .integrations import supabase
from .models import user
from .security import password_hash, password_matches
from .validation import AppError, credentials, email_address


def authenticate(req, registering):
    name, email, password = credentials(req.data, registering)
    if req.settings.public_features()["auth"] == "supabase":
        identity = supabase.authenticate(req.settings, email, password, name)
        if identity is None:
            return 200, {"confirmationRequired": True}
        with transaction(req.db):
            account = req.db.execute(
                "SELECT u.* FROM users u JOIN auth_identities i ON i.user_id = u.id WHERE i.subject = ?",
                (identity["id"],),
            ).fetchone()
            if not account:
                if user.by_email(req.db, email):
                    raise AppError(409, "That address is already linked to another account.")
                metadata = identity.get("user_metadata") or {}
                display = str(metadata.get("name") or name or "PaySplit member")[:80]
                account = user.create(req.db, display, email, "external")
                req.db.execute("INSERT INTO auth_identities VALUES (?, ?)", (identity["id"], account["id"]))
            return 200, user.start_session(req.db, account)
    with transaction(req.db):
        account = user.by_email(req.db, email)
        if registering:
            if account:
                raise AppError(409, "An account with that email already exists.")
            account = user.create(req.db, name, email, password_hash(password))
        elif not account or not password_matches(password, account["password_hash"]):
            raise AppError(401, "Email or password is incorrect.")
        return 200, user.start_session(req.db, account)


def register(req):
    return authenticate(req, True)


def login(req):
    return authenticate(req, False)


def resend_confirmation(req):
    if req.settings.public_features()["auth"] != "supabase":
        raise AppError(400, "Local PaySplit accounts can sign in without email confirmation.")
    supabase.resend_confirmation(req.settings, email_address(req.data))
    return 200, {"ok": True}


def logout(req):
    user.end_session(req.db, req.token)
    return 200, {"ok": True}
