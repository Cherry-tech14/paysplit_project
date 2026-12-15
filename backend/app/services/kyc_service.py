import secrets

from ..database import transaction
from ..integrations import didit, dojah
from ..models import audit
from ..validation import AppError, timestamp
from . import notification_service, regions


def setup_issue(settings):
    mode = settings.kyc_mode
    if mode == "didit":
        missing = []
        if not settings.didit_key:
            missing.append("DIDIT_SANDBOX_API_KEY")
        if not settings.didit_workflow:
            missing.append("DIDIT_SANDBOX_WORKFLOW_ID")
        if missing:
            return ("The Didit sandbox configuration is incomplete. Add " + " and ".join(missing) +
                    " in Render, save the changes, and redeploy PaySplit.")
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


def resume_url(value):
    if not value:
        return ""
    try:
        return didit.hosted_url(value)
    except AppError:
        return ""


def member_settings(db, uid, settings):
    member = db.execute("SELECT country, identity_method FROM users WHERE id = ? AND closed_at IS NULL", (uid,)).fetchone()
    return member, regions.for_member(settings, member) if member else None


def choose_method(db, uid, settings, method):
    member, regional = member_settings(db, uid, settings)
    region = regions.supported(settings).get((member["country"] or "NG") if member else "NG")
    if not region or not isinstance(method, str) or method not in {item["code"] for item in region["methods"]}:
        raise AppError(400, "Choose an available identity verification method.")
    with transaction(db):
        member, regional = member_settings(db, uid, settings)
        current = current_check(db, uid, regional) if regional else None
        if current and current["status"] in {"approved", "pending"} and member["identity_method"] not in (None, method):
            raise AppError(409, "Resume the identity verification already in progress.")
        db.execute("UPDATE users SET identity_method = ? WHERE id = ?", (method, uid))


def status(db, uid, settings):
    member, configured = member_settings(db, uid, settings)
    if configured is None:
        return {"mode": "unconfigured", "status": "setup_required", "stage": "action_required", "kyc": False,
                "identityPassed": False, "livenessPassed": False, "livenessRequired": True,
                "message": "Choose a supported country and complete the required verification."}
    settings = configured
    mode = settings.kyc_mode
    result = {"mode": mode, "status": "not_started", "stage": "not_started", "kyc": False,
              "identityPassed": False, "livenessPassed": False, "livenessRequired": settings.liveness_required,
              "identityMethod": member["identity_method"]}
    issue = setup_issue(settings)
    if issue:
        return {**result, "status": "setup_required", "stage": "action_required", "message": issue}
    if mode == "demo":
        # A web or scheduler process started without its environment must not downgrade a hosted account.
        row = db.execute("""SELECT kyc,
                            EXISTS(SELECT 1 FROM auth_identities WHERE user_id = users.id) OR
                            EXISTS(SELECT 1 FROM checkout_intents WHERE user_id = users.id) OR
                            EXISTS(SELECT 1 FROM salary_accounts WHERE user_id = users.id
                                   AND COALESCE(integration, provider) IN ('paystack', 'hepaid')) OR
                            EXISTS(SELECT 1 FROM kyc_requests WHERE user_id = users.id) OR
                            EXISTS(SELECT 1 FROM kyc_checks WHERE user_id = users.id) AS hosted
                            FROM users WHERE id = ?""", (uid,)).fetchone()
        if row and row["hosted"]:
            return {**result, "mode": "unconfigured", "status": "setup_required", "stage": "action_required",
                    "message": "Load the sandbox provider settings to verify this account."}
        if row and row["kyc"]:
            result.update(kyc=True, status="demo_complete", stage="approved")
    else:
        row = current_check(db, uid, settings)
        if row:
            identity, liveness = bool(row["identity_passed"]), bool(row["liveness_passed"])
            stage = {"pending": "in_progress", "approved": "approved", "declined": "rejected", "incomplete": "action_required"}
            current_stage = "reverification_required" if row["review_state"] == "profile_changed" else row["review_state"]
            result.update(status=row["status"], stage=current_stage or stage[row["status"]],
                          identityPassed=identity, livenessPassed=liveness,
                          kyc=row["status"] == "approved" and identity and liveness)
            url = resume_url(row["hosted_url"])
            if url and row["status"] == "pending" and result["stage"] != "pending_review":
                result["url"] = url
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


def save_request(db, uid, settings, reference, previous, hosted_url=""):
    # Concurrent starts can reuse a pending request. Only a terminal unsuccessful attempt can be replaced.
    db.execute("""INSERT INTO kyc_checks (user_id, provider, workflow, reference, status, hosted_url, updated_at)
                  VALUES (?, ?, ?, ?, 'pending', ?, ?)
                  ON CONFLICT(user_id, provider, workflow) DO UPDATE SET reference = excluded.reference,
                    status = 'pending', identity_passed = 0, liveness_passed = 0,
                    hosted_url = excluded.hosted_url, updated_at = excluded.updated_at, review_state = NULL
                  WHERE kyc_checks.status IN ('declined', 'incomplete') AND kyc_checks.reference = ?
                    AND kyc_checks.reference <> excluded.reference""",
               (*scope(uid, settings), reference, hosted_url, timestamp(), previous["reference"] if previous else None))


def sync_didit(db, uid, settings, row):
    decision, url = didit.decision(settings, uid, row["reference"])
    hosted_url = resume_url(url)
    # A slow provider response must not overwrite a newer decision or a replacement session.
    with transaction(db):
        changed = db.execute("""UPDATE kyc_checks SET status = ?, identity_passed = ?, liveness_passed = ?, review_state = ?,
                                hosted_url = COALESCE(NULLIF(?, ''), hosted_url), updated_at = ?
                                WHERE user_id = ? AND provider = ? AND workflow = ? AND reference = ? AND updated_at = ?""",
                             (*decision, hosted_url, timestamp(), *scope(uid, settings),
                              row["reference"], row["updated_at"])).rowcount
        if not changed:
            now = current_check(db, uid, settings)
            if (not now or now["reference"] != row["reference"]
                    or (now["status"], now["identity_passed"], now["liveness_passed"], now["review_state"]) != decision):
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

    _, settings = member_settings(db, uid, settings)
    if initial["mode"] == "didit":
        row = current_check(db, uid, settings)
        if row and row["status"] == "pending":
            result, url = sync_didit(db, uid, settings, row)
            if result["status"] == "pending" and result["stage"] != "pending_review":
                result["url"] = didit.hosted_url(url) if url else resume_url(row["hosted_url"])
            return result
        reference, url = didit.create(settings, uid)
        with transaction(db):
            save_request(db, uid, settings, reference, row, url)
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
    _, regional = member_settings(db, uid, settings)
    if regional and regional.kyc_mode == "didit" and not setup_issue(regional):
        row = current_check(db, uid, regional)
        if row and row["review_state"] != "profile_changed":
            result, url = sync_didit(db, uid, regional, row)
            if result["status"] == "pending" and result["stage"] != "pending_review":
                result["url"] = didit.hosted_url(url) if url else resume_url(row["hosted_url"])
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
