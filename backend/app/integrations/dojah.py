import hashlib
import hmac
import json

from ..validation import AppError


def verification_event(settings, raw, signature):
    """Accept an EasyOnboard result only after authenticating its original bytes."""
    if not settings.dojah_key or not settings.dojah_widget:
        raise AppError(503, "Dojah verification is unavailable.")
    expected = hmac.new(settings.dojah_key.encode(), raw, hashlib.sha256).hexdigest()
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
    metadata = event.get("metadata")
    if not isinstance(metadata, dict) or event.get("widget_id") != settings.dojah_widget:
        return None
    if str(event.get("verification_status", "")).lower() != "completed":
        return None
    nonce, reference = metadata.get("paysplit_request"), event.get("reference_id")
    if not isinstance(nonce, str) or not isinstance(reference, str) or not reference:
        return None
    return nonce, reference
