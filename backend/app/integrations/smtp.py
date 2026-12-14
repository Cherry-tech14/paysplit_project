import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from hashlib import sha256

from ..validation import AppError
from .email_content import html_message


def configured(settings):
    return bool(settings.smtp_host and settings.smtp_username and settings.smtp_password and settings.email_from)


def security(settings):
    choice = settings.smtp_security or ("starttls" if settings.smtp_port == 587 else "ssl")
    if choice not in {"ssl", "starttls"}:
        raise AppError(503, "SMTP_SECURITY must be ssl or starttls.")
    return choice


def send_receipt(settings, recipient, subject, message, split_id):
    return send_email(settings, recipient, subject, message, "paysplit-receipt-" + split_id)


def send_email(settings, recipient, subject, message, idempotency_key):
    if not configured(settings):
        raise AppError(503, "Email receipts need a configured sender.")
    sender = settings.email_from
    if not parseaddr(sender)[1]:
        raise AppError(503, "EMAIL_FROM must be a valid sender address.")
    email = EmailMessage()
    email["From"] = sender
    email["To"] = recipient
    email["Subject"] = subject
    domain = parseaddr(sender)[1].rpartition("@")[2] or "localhost"
    email["Message-ID"] = f"<{sha256(idempotency_key.encode()).hexdigest()}@{domain}>"
    email.set_content(message)
    email.add_alternative(html_message(message), subtype="html")
    server = None
    try:
        if security(settings) == "ssl":
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15,
                                      context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
            server.ehlo()
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
        server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(email)
    except (smtplib.SMTPException, OSError) as error:
        raise AppError(502, "The email provider could not send this message.") from error
    finally:
        if server is not None:
            try:
                server.quit()
            except (smtplib.SMTPException, OSError):
                pass
    return {"id": email["Message-ID"]}
