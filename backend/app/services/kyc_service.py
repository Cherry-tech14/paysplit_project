import secrets

from ..database import transaction
from ..integrations import didit, dojah
from ..models import audit
from ..validation import AppError, timestamp
from . import notification_service


def setup_issue(settings):
    mode = settings.kyc_mode
    if mode == "didit" and not (settings.didit_key and settings.didit_workflow):
        return "Add both the Didit sandbox API key and workflow ID to enable verification."
    if mode == "ninja":
        return "Ninja identity lookup is awaiting integration. A Didit sandbox workflow can run both required checks."
    if mode == "dojah" and not all((settings.dojah_app_id, settings.dojah_public_key,
                                   settings.dojah_widget, settings.dojah_webhook_secret)):
        return "Configure the Dojah app ID, public key, widget ID and webhook signing secret."
    if mode == "unconfigured":
        return "Set up a verification provider with Nigerian ID lookup and camera liveness."
    return ""


def scope(uid, settings):
    workflow = settings.didit_workflow if settings.kyc_mode == "didit" else settings.dojah_widget
    return uid, settings.kyc_mode, workflow


def current_check(db, uid, settings):
    return db.execute("""SELECT * FROM kyc_checks
                         WHERE user_id = ? AND provider = ? AND workflow = ?""", scope(uid, settings)).fetchone()


def status(db, uid, settings):
    mode = settings.kyc_mode
    result = {"mode": mode, "status": "not_started", "kyc": False, "identityPassed": False, "livenessPassed": False}
    issue = setup_issue(settings)
    if issue:
        return {**result, "status": "setup_required", "message": issue}
    if mode == "demo":
        # A web or scheduler process started without its environment must not downgrade a hosted account.
        row = db.execute("""SELECT kyc,
                            EXISTS(SELECT 1 FROM auth_identities WHERE user_id = users.id) OR
                            EXISTS(SELECT 1 FROM checkout_intents WHERE user_id = users.id) OR
                            EXISTS(SELECT 1 FROM kyc_requests WHERE user_id = users.id) OR
                            EXISTS(SELECT 1 FROM kyc_checks WHERE user_id = users.id) AS hosted
                            FROM users WHERE id = ?""", (uid,)).fetchone()
        if row and row["hosted"]:
            return {**result, "mode": "unconfigured", "status": "setup_required",
                    "message": "Load the sandbox provider settings to verify this account."}
        if row and row["kyc"]:
            result.update(kyc=True, status="demo_complete")
    else:
        row = current_check(db, uid, settings)
        if row:
            identity, liveness = bool(row["identity_passed"]), bool(row["liveness_passed"])
            result.update(status=row["status"], identityPassed=identity, livenessPassed=liveness,
                          kyc=row["status"] == "approved" and identity and liveness)
    return result


def verified(db, uid, settings):
    return status(db, uid, settings)["kyc"]


def demo_verify(db, uid, settings):
    with transaction(db):
        if status(db, uid, settings)["mode"] != "demo":
            raise AppError(403, "Complete the Nigerian ID and liveness checks with the configured provider.")
        if db.execute("UPDATE users SET kyc = 1 WHERE id = ? AND kyc = 0", (uid,)).rowcount:
            audit.record(db, uid, "verification_demo_complete")
        return status(db, uid, settings)


def save_request(db, uid, settings, reference, previous):
    # Concurrent starts can reuse a pending request. Only a terminal unsuccessful attempt can be replaced.
    db.execute("""INSERT INTO kyc_checks (user_id, provider, workflow, reference, status, updated_at)
                  VALUES (?, ?, ?, ?, 'pending', ?)
                  ON CONFLICT(user_id, provider, workflow) DO UPDATE SET reference = excluded.reference,
                    status = 'pending', identity_passed = 0, liveness_passed = 0, updated_at = excluded.updated_at
                  WHERE kyc_checks.status IN ('declined', 'incomplete') AND kyc_checks.reference = ?
                    AND kyc_checks.reference <> excluded.reference""",
               (*scope(uid, settings), reference, timestamp(), previous["reference"] if previous else None))


def sync_didit(db, uid, settings, row):
    decision, url = didit.decision(settings, uid, row["reference"])
    # A slow provider response must not overwrite a newer decision or a replacement session.
    with transaction(db):
        changed = db.execute("""UPDATE kyc_checks SET status = ?, identity_passed = ?, liveness_passed = ?, updated_at = ?
                                WHERE user_id = ? AND provider = ? AND workflow = ? AND reference = ? AND updated_at = ?""",
                             (*decision, timestamp(), *scope(uid, settings), row["reference"], row["updated_at"])).rowcount
        if not changed:
            now = current_check(db, uid, settings)
            if (not now or now["reference"] != row["reference"]
                    or (now["status"], now["identity_passed"], now["liveness_passed"]) != decision):
                raise AppError(409, "Verification changed during this request. Refresh your status and try again.")
        elif row["status"] != decision[0]:
            audit.record(db, uid, "verification_" + decision[0])
            notification_service.verification_result(db, uid, row["reference"], decision[0])
        return status(db, uid, settings), url


def start(db, user, settings):
    uid = user["id"]
    initial = status(db, uid, settings)
    if initial["status"] == "setup_required":
        raise AppError(503, initial["message"])
    if initial["mode"] == "demo":
        raise AppError(400, "Use the local demo verification.")
    if initial["kyc"]:
        return initial

    if initial["mode"] == "didit":
        row = current_check(db, uid, settings)
        if row and row["status"] == "pending":
            result, url = sync_didit(db, uid, settings, row)
            if result["status"] == "pending":
                result["url"] = didit.hosted_url(url)
            return result
        reference, url = didit.create(settings, uid)
        with transaction(db):
            save_request(db, uid, settings, reference, row)
            row = current_check(db, uid, settings)
            result = status(db, uid, settings)
            if row["status"] == "pending":
                if row["reference"] != reference:
                    raise AppError(409, "A verification is already in progress. Resume it from the verification page.")
                result["url"] = url
            return result

    with transaction(db):
        save_request(db, uid, settings, secrets.token_urlsafe(32), current_check(db, uid, settings))
        result = status(db, uid, settings)
        if result["status"] == "pending":
            reference = current_check(db, uid, settings)["reference"]
            result.update(app_id=settings.dojah_app_id, p_key=settings.dojah_public_key, type="custom",
                          config={"widget_id": settings.dojah_widget}, reference_id=reference,
                          metadata={"paysplit_request": reference}, user_data={"email": user["email"]})
        return result


def refresh(db, uid, settings):
    if settings.kyc_mode == "didit" and not setup_issue(settings):
        row = current_check(db, uid, settings)
        if row:
            result, _ = sync_didit(db, uid, settings, row)
            return result
    return status(db, uid, settings)


def receive(db, settings, raw, signature):
    if settings.kyc_mode != "dojah" or setup_issue(settings):
        raise AppError(503, "The Dojah webhook is not configured.")
    event = dojah.verification_event(settings, raw, signature)
    if event:
        reference, verdict, identity, liveness = event
        with transaction(db):
            check = db.execute(
                """UPDATE kyc_checks SET status = ?, identity_passed = ?, liveness_passed = ?, updated_at = ?
                   WHERE provider = 'dojah' AND workflow = ? AND reference = ? AND status = 'pending' RETURNING user_id""",
                (verdict, identity, liveness, timestamp(), settings.dojah_widget, reference),
            ).fetchone()
            if check:
                audit.record(db, check["user_id"], "verification_" + verdict)
                notification_service.verification_result(db, check["user_id"], reference, verdict)
    return {"ok": True}
