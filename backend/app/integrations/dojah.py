import hashlib
import hmac
import json

from ..validation import AppError


def verification_event(settings, raw, signature):
    """Accept an EasyOnboard result only after authenticating its original bytes."""
    if not settings.dojah_webhook_secret or not settings.dojah_widget:
        raise AppError(503, "Dojah verification is unavailable.")
    expected = hmac.new(settings.dojah_webhook_secret.encode(), raw, hashlib.sha256).hexdigest()
    if not signature.isascii() or not hmac.compare_digest(signature, expected):
        raise AppError(403, "Invalid verification signature.")
    try:
        event = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise AppError(400, "Invalid verification event.") from None
    if not isinstance(event, dict):
        raise AppError(400, "Invalid verification event.")
    if "verification_status" not in event and isinstance(event.get("data"), dict):
        event = event["data"]
    reference = event.get("reference_id")
    if not isinstance(reference, str) or not reference or event.get("widget_id") != settings.dojah_widget:
        return None
    lifecycle = str(event.get("verification_status", "")).lower()
    if lifecycle in ("failed", "abandoned"):
        return reference, "declined", False, False
    if lifecycle != "completed":
        return None
    steps = event.get("data")
    steps = steps if isinstance(steps, dict) else {}
    government = steps.get("government_data")
    selfie = steps.get("selfie")
    identity = False
    if isinstance(government, dict) and government.get("status") is True:
        evidence = government.get("data")
        if isinstance(evidence, dict):
            for kind in ("nin", "bvn"):
                record = evidence.get(kind)
                if isinstance(record, dict) and isinstance(record.get("entity"), dict) and record["entity"]:
                    identity = True
                    break
    liveness = (isinstance(selfie, dict) and selfie.get("status") is True
                and str(event.get("verification_mode", "")).upper() == "LIVENESS")
    if event.get("status") is not True:
        status = "declined"
    else:
        status = "approved" if identity and liveness else "incomplete"
    return reference, status, identity, liveness
