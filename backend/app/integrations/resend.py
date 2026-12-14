from .http_client import request_json
from .email_content import html_message
from ..validation import AppError


def configured(settings):
    return bool(settings.resend_key and settings.email_from)


def send_receipt(settings, recipient, subject, message, split_id):
    return send_email(settings, recipient, subject, message, "paysplit-receipt-" + split_id)


def send_email(settings, recipient, subject, message, idempotency_key):
    if not settings.resend_key or not settings.email_from:
        raise AppError(503, "Email receipts need a configured sender.")
    result = request_json(
        "https://api.resend.com/emails",
        {"Authorization": "Bearer " + settings.resend_key, "Idempotency-Key": idempotency_key},
        {"from": settings.email_from, "to": [recipient], "subject": subject, "text": message,
         "html": html_message(message)},
    )
    if not result.get("id"):
        raise AppError(502, "Resend did not acknowledge the receipt.")
    return {"id": result["id"]}
