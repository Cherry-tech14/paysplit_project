from urllib.parse import quote, urlsplit

from .http_client import ProviderRejection, request_json
from ..validation import AppError


SESSIONS = "https://verification.didit.me/v3/session/"


def call(settings, endpoint="", payload=None):
    if not settings.didit_key or not settings.didit_workflow:
        raise AppError(503, "Set the Didit sandbox API key and sandbox workflow ID before starting verification.")
    try:
        return request_json(SESSIONS + endpoint, {"x-api-key": settings.didit_key}, payload)
    except ProviderRejection as error:
        if error.status_code in (401, 403):
            raise AppError(503, "Check the Didit sandbox key and its Sessions Read and Write permissions.") from None
        if error.status_code == 429:
            raise AppError(429, "Didit’s sandbox rate limit was reached. Try again later.") from None
        raise AppError(502, "Didit could not process the request. Check the sandbox workflow and session in Didit.") from None


def create(settings, uid):
    # Didit rejects sandbox_scenario on live applications. Keep the scenario under server control.
    result = call(settings, payload={"workflow_id": settings.didit_workflow, "vendor_data": uid,
                                     "sandbox_scenario": settings.didit_scenario})
    reference = result.get("session_id")
    # Didit can omit session_kind when creating a session. The decision must identify a user session.
    if (result.get("session_kind", "user") != "user"
            or not isinstance(reference, str) or not reference or len(reference) > 128
            or result.get("workflow_id") != settings.didit_workflow or result.get("vendor_data") != uid):
        raise AppError(502, "Didit returned an unexpected verification session.")
    return reference, hosted_url(result.get("url"))


def hosted_url(url):
    try:
        address = urlsplit(url if isinstance(url, str) else "")
    except ValueError:
        raise AppError(502, "Didit returned an invalid verification link.") from None
    if address.scheme != "https" or address.netloc != "verify.didit.me" or not address.path.strip("/"):
        raise AppError(502, "Didit returned an invalid verification link.")
    return url


def all_approved(rows):
    return (isinstance(rows, list) and bool(rows)
            and all(isinstance(row, dict) and str(row.get("status")).lower() == "approved" for row in rows))


def nigerian_lookup(row):
    evidence = row.get("id_lookup")
    # Didit's Nigerian registry lookup supports NIN and BVN. A document scan has a different method.
    return (row.get("verification_method") == "id_lookup" and row.get("issuing_state") == "NGA"
            and isinstance(evidence, dict) and evidence.get("outcome") == "match")


def decision(settings, uid, reference):
    result = call(settings, quote(reference, safe="") + "/decision/")
    if (result.get("session_kind") != "user" or result.get("session_id") != reference
            or result.get("vendor_data") != uid or result.get("workflow_id") != settings.didit_workflow):
        raise AppError(502, "Didit returned a decision for a different verification session.")
    ids = result.get("id_verifications")
    identity_check = nigerian_lookup if settings.identity_state == "NGA" else (
        lambda row: row.get("issuing_state") == settings.identity_state
    )
    identity = all_approved(ids) and any(identity_check(row) for row in ids)
    liveness = not settings.liveness_required or all_approved(result.get("liveness_checks"))
    overall = str(result.get("status", "")).strip().lower()
    if overall == "approved":
        status = "approved" if identity and liveness else "incomplete"
        stage = "approved" if status == "approved" else "action_required"
    elif overall in ("declined", "expired", "abandoned", "kyc expired"):
        status = "declined"
        stage = "reverification_required" if overall in ("expired", "kyc expired") else "rejected"
    else:
        status = "pending"
        stage = {"in review": "pending_review", "pending review": "pending_review",
                 "action required": "action_required", "resubmission requested": "action_required"}.get(overall, "in_progress")
    return (status, identity, liveness, stage), result.get("session_url")
