from .database import transaction
from .integrations import supabase
from .models import audit, user
from .security import new_id, password_hash, password_matches
from .services import notification_service
from .validation import AppError, credentials, email_address, timestamp


def start_account_session(db, account, registering):
    result = user.start_session(db, account)
    audit.record(db, account["id"], "registered" if registering else "signed_in")
    if not registering:
        notification_service.record(db, account["id"], "login-" + new_id(), "New PaySplit sign-in",
                                    "A new sign-in to your PaySplit account was recorded.")
    return 200, result


def authenticate(req, registering):
    name, email, password = credentials(req.data, registering)
    if req.settings.public_features()["auth"] == "supabase":
        identity = supabase.authenticate(req.settings, email, password, name)
        if identity is None:
            return 200, {"confirmationRequired": True}
        with transaction(req.db):
            if user.identity_deleted(req.db, identity["id"]):
                raise AppError(401, "This PaySplit account has been deleted.", "account_deleted")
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
            return start_account_session(req.db, account, registering)
    with transaction(req.db):
        account = user.by_email(req.db, email)
        if registering:
            if account:
                raise AppError(409, "An account with that email already exists.")
            account = user.create(req.db, name, email, password_hash(password))
        elif not account or not password_matches(password, account["password_hash"]):
            raise AppError(401, "Email or password is incorrect.")
        return start_account_session(req.db, account, registering)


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


def delete_account(req):
    with transaction(req.db):
        account = user.session_user(req.db, req.token)
        if account is None:
            raise AppError(401, "Sign in to continue.")
        uid = account["id"]
        active_payout = req.db.execute(
            """SELECT 1 FROM payouts p JOIN transactions t ON t.id = p.transaction_id
               WHERE t.user_id = ? AND p.lease_until > ? LIMIT 1""",
            (uid, timestamp()),
        ).fetchone()
        if active_payout:
            raise AppError(409, "A Paystack payout check is running. Try again once it finishes.")
        user.delete_account(req.db, uid)
    return 200, {"ok": True}
