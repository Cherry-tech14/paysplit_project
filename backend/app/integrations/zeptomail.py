import logging
from email.utils import parseaddr

from ..validation import AppError
from .email_content import html_message
from .http_client import ProviderRejection, request_json


def token(settings):
    return settings.zeptomail_api_token or settings.smtp_password


def configured(settings):
    return bool(token(settings) and parseaddr(settings.email_from)[1])


def send_receipt(settings, recipient, subject, message, split_id):
    return send_email(settings, recipient, subject, message, "paysplit-receipt-" + split_id)


def send_email(settings, recipient, subject, message, idempotency_key):
    sender_name, sender_address = parseaddr(settings.email_from)
    if not token(settings) or not sender_address:
        raise AppError(503, "Email receipts need a configured sender.")
    try:
        result = request_json(
            settings.zeptomail_api_url,
            {"Authorization": "Zoho-enczapikey " + token(settings)},
            {
                "from": {"address": sender_address, "name": sender_name or "PaySplit"},
                "to": [{"email_address": {"address": recipient, "name": ""}}],
                "subject": subject,
                "htmlbody": html_message(message),
                "textbody": message,
            },
        )
    except ProviderRejection as error:
        logging.warning("ZeptoMail API rejected the message with status %s", error.status_code)
        if error.status_code in {401, 403}:
            raise AppError(502, "The email provider rejected the ZeptoMail API token. Check SMTP_PASSWORD "
                                "or ZEPTOMAIL_API_TOKEN in Render.", "zeptomail_auth_failed") from None
        raise AppError(502, "The email provider rejected the sender or recipient. Verify EMAIL_FROM uses "
                            "the verified talentnation.ai domain and the recipient address is valid.",
                       "zeptomail_rejected") from None
    except AppError:
        logging.warning("ZeptoMail API request failed")
        raise AppError(502, "PaySplit could not reach the email provider over HTTPS. Check the Render logs "
                            "and try again.", "zeptomail_unreachable") from None
    reference = result.get("request_id") or result.get("id")
    if not reference:
        raise AppError(502, "The email provider did not acknowledge the message.", "zeptomail_no_ack")
    return {"id": str(reference)}
