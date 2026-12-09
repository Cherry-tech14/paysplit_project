import secrets

from ..database import transaction
from ..integrations import dojah
from ..validation import AppError


def verified(db, uid, settings):
    if settings.dojah_enabled:
        row = db.execute("SELECT verified FROM kyc_requests WHERE user_id = ?", (uid,)).fetchone()
    else:
        row = db.execute("SELECT kyc FROM users WHERE id = ?", (uid,)).fetchone()
    return bool(row and row[0])


def demo_verify(db, uid, settings):
    if settings.dojah_enabled:
        raise AppError(403, "Complete the hosted identity check.")
    db.execute("UPDATE users SET kyc = 1 WHERE id = ?", (uid,))
    return {"kyc": True}


def start(db, user, settings):
    if not all((settings.dojah_key, settings.dojah_public_key, settings.dojah_app_id, settings.dojah_widget)):
        raise AppError(503, "Hosted verification needs a configured Dojah widget.")
    with transaction(db):
        db.execute("INSERT OR IGNORE INTO kyc_requests(user_id, nonce) VALUES (?, ?)",
                   (user["id"], secrets.token_urlsafe(32)))
        nonce = db.execute("SELECT nonce FROM kyc_requests WHERE user_id = ?", (user["id"],)).fetchone()[0]
    return {"app_id": settings.dojah_app_id, "p_key": settings.dojah_public_key, "type": "custom",
            "config": {"widget_id": settings.dojah_widget}, "metadata": {"paysplit_request": nonce},
            "user_data": {"email": user["email"]}}


def receive(db, settings, raw, signature):
    result = dojah.verification_event(settings, raw, signature)
    if result:
        nonce, reference = result
        db.execute("""UPDATE kyc_requests SET verified = 1, provider_reference = ?
                      WHERE nonce = ? AND verified = 0""", (reference, nonce))
    return {"ok": True}
