import logging
import secrets
import time
from urllib.parse import urlsplit

from . import links
from .database import transaction
from .integrations import email as email_delivery, supabase
from .models import audit, user
from .security import new_id, password_hash, password_matches, token_hash
from .services import notification_service
from .validation import AppError, credentials, email_address, person_names, text_field, timestamp


def issue_challenge(db, uid, purpose, *, cooldown=0):
    value = secrets.token_urlsafe(32)
    now = int(time.time())
    changed = db.execute(
        """INSERT INTO auth_challenges(user_id, purpose, digest, expires_at, issued_at) VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(user_id, purpose) DO UPDATE SET digest = excluded.digest, expires_at = excluded.expires_at,
           issued_at = excluded.issued_at WHERE auth_challenges.issued_at <= ?""",
        (uid, purpose, token_hash(value), now + (3600 if purpose == "email" else 1800), now, now - cooldown),
    ).rowcount
    return value if changed else None


def consume_challenge(db, data, purpose):
    digest = token_hash(text_field(data, "token", "confirmation token", 100))
    row = db.execute(
        "DELETE FROM auth_challenges WHERE digest = ? AND purpose = ? AND expires_at > ? RETURNING user_id",
        (digest, purpose, int(time.time())),
    ).fetchone()
    if not row:
        raise AppError(400, "This link has expired or was already used. Request a new one.")
    return row["user_id"]


def send_challenge(settings, email, value, *, password=False):
    origin = links.public_origin(settings)
    url = urlsplit(origin)
    if (not url.hostname or url.username or url.password or url.path or url.query or url.fragment
            or (url.scheme != "https" and (url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1"}))):
        raise AppError(503, "Configure the PaySplit public origin before sending account links.")
    subject = "Reset your PaySplit admin password" if password else "Confirm your PaySplit email"
    path = "/pages/admin-login.html#reset=" if password else "/pages/login.html#verify-email="
    email_delivery.send_email(settings, email, subject, f"{subject} using this link\n\n{origin}{path}{value}",
                              "paysplit-account-" + token_hash(value))


def email_pending(req, account, *, send):
    result = {"confirmationRequired": True}
    sender = email_delivery.configured(req.settings)
    demo = not sender and req.settings.kyc_mode == "demo"
    if demo or (sender and send):
        value = issue_challenge(req.db, account["id"], "email", cooldown=0 if demo else 60)
        if demo:
            result["demoToken"] = value
        elif value:
            send_challenge(req.settings, account["email"], value)
    return result


def confirm_email(req):
    with transaction(req.db):
        uid = consume_challenge(req.db, req.data, "email")
        req.db.execute("UPDATE users SET email_verified = 1 WHERE id = ? AND role = 'member'", (uid,))
        audit.record(req.db, uid, "email_verified")
        notification_service.welcome(req.db, uid, req.settings)
    return 200, {"ok": True}


def start_account_session(db, account, registering, settings):
    result = user.start_session(db, account)
    audit.record(db, account["id"], "registered" if registering else "signed_in")
    if not registering:
        link = links.setup_url(settings)
        notification_service.record(db, account["id"], "login-" + new_id(), "New PaySplit sign-in",
                                    f"A new sign-in to your PaySplit account was recorded. "
                                    f"Review your account and finish setting up your profile: {link}",
                                    required=True)
    return 200, result


def authenticate(req, registering):
    name, email, password = credentials(req.data, registering)
    named = registering and ("firstName" in req.data or "lastName" in req.data or not req.settings.legacy_demo)
    first, last = person_names(req.data) if named else ("", "")
    if req.settings.public_features()["auth"] == "supabase":
        if registering and user.by_email(req.db, email):
            raise AppError(409, "An account with that email already exists.", "email_in_use")
        metadata = {"first_name": first, "last_name": last} if named else None
        identity = supabase.authenticate(req.settings, email, password, name, profile=metadata)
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
                    raise AppError(409, "An account with that email already exists.", "email_in_use")
                metadata = identity.get("user_metadata")
                metadata = metadata if isinstance(metadata, dict) else {}
                display = str(metadata.get("name") or name or "PaySplit member")[:80]
                account = user.create(req.db, display, email, "external",
                                      first_name=str(metadata.get("first_name") or first)[:40],
                                      last_name=str(metadata.get("last_name") or last)[:40])
                req.db.execute("INSERT INTO auth_identities VALUES (?, ?)", (identity["id"], account["id"]))
                if not req.settings.legacy_demo:
                    audit.record(req.db, account["id"], "registered")
                    audit.record(req.db, account["id"], "email_verified")
                    notification_service.welcome(req.db, account["id"], req.settings)
            return start_account_session(req.db, account, registering, req.settings)
    pending = None
    created = False
    with transaction(req.db):
        account = user.by_email(req.db, email)
        if registering:
            if account:
                retryable = (not account["email_verified"] and account["role"] == "member"
                             and password_matches(password, account["password_hash"]))
                if not retryable:
                    raise AppError(409, "An account with that email already exists.")
            email_problem = email_delivery.configuration_error(req.settings) if named and req.settings.kyc_mode != "demo" else ""
            if email_problem:
                raise AppError(503, email_problem, "email_not_configured")
            if not account:
                account = user.create(req.db, name, email, password_hash(password), first_name=first, last_name=last,
                                      verified=not named)
                created = True
                if named:
                    audit.record(req.db, account["id"], "registered")
        elif not account or account["role"] != "member" or not password_matches(password, account["password_hash"]):
            raise AppError(401, "Email or password is incorrect.")
        if account["email_verified"]:
            return start_account_session(req.db, account, registering, req.settings)
        pending = account
    try:
        return 200, email_pending(req, pending, send=registering)
    except AppError:
        with transaction(req.db):
            if created:
                req.db.execute("DELETE FROM users WHERE id = ? AND email_verified = 0", (pending["id"],))
            else:
                req.db.execute("DELETE FROM auth_challenges WHERE user_id = ? AND purpose = 'email'", (pending["id"],))
        raise


def register(req):
    return authenticate(req, True)


def login(req):
    return authenticate(req, False)


def resend_confirmation(req):
    if req.settings.public_features()["auth"] != "supabase":
        email = email_address(req.data)
        if not email_delivery.configured(req.settings):
            raise AppError(400, "Sign in with your password to request a new demo verification code.")
        account = user.by_email(req.db, email)
        if account and account["role"] == "member" and not account["email_verified"]:
            try:
                email_pending(req, account, send=True)
            except AppError:
                logging.warning("Could not send a PaySplit email confirmation.")
        return 200, {"ok": True}
    supabase.resend_confirmation(req.settings, email_address(req.data))
    return 200, {"ok": True}


def logout(req):
    user.end_session(req.db, req.token)
    return 200, {"ok": True}


def confirm_current_password(req):
    password = req.data.get("currentPassword")
    if not isinstance(password, str) or not 10 <= len(password) <= 1024:
        raise AppError(400, "Enter your current password to confirm this change.")
    identity = req.db.execute("SELECT subject FROM auth_identities WHERE user_id = ?", (req.uid,)).fetchone()
    if identity:
        verified = supabase.authenticate(req.settings, req.user["email"], password)
        if not verified or verified["id"] != identity["subject"]:
            raise AppError(403, "The current password could not be confirmed.")
    elif not password_matches(password, req.user["password_hash"]):
        raise AppError(403, "The current password is incorrect.")


def delete_account(req):
    if not req.settings.legacy_demo:
        confirm_current_password(req)
    with transaction(req.db):
        account = user.session_user(req.db, req.token)
        if account is None:
            raise AppError(401, "Sign in to continue.")
        uid = account["id"]
        active_payout = req.db.execute(
            """SELECT 1 FROM payouts p JOIN transactions t ON t.id = p.transaction_id
               WHERE t.user_id = ? AND (p.lease_until > ? OR t.status IN ('pending', 'retrying', 'approval_required')) LIMIT 1""",
            (uid, timestamp()),
        ).fetchone()
        if active_payout:
            raise AppError(409, "A Paystack payout is still being reconciled. Try again once it finishes.")
        if req.db.execute(
            """SELECT 1 FROM salary_accounts WHERE user_id = ? AND integration IN ('paystack', 'hepaid')
               AND (account_number IS NOT NULL OR provision_lease > ?)""", (uid, timestamp()),
        ).fetchone():
            raise AppError(409, "Contact support to close your Paystack salary account before deleting your profile.")
        if req.settings.legacy_demo:
            user.delete_account(req.db, uid)
        else:
            user.close_account(req.db, uid)
            audit.record(req.db, uid, "account_closed")
    return 200, {"ok": True}
