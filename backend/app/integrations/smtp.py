import logging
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
    stage = "connect"
    try:
        if security(settings) == "ssl":
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout,
                                      context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout)
            server.ehlo()
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
        stage = "login"
        server.login(settings.smtp_username, settings.smtp_password)
        stage = "send"
        server.send_message(email)
    except smtplib.SMTPAuthenticationError as error:
        logging.warning("SMTP login failed with status %s", error.smtp_code)
        raise AppError(502, "The email provider rejected the SMTP login. Check SMTP_USERNAME and "
                            "SMTP_PASSWORD in Render.", "smtp_auth_failed") from None
    except smtplib.SMTPRecipientsRefused as error:
        logging.warning("SMTP recipient was rejected: %s", error.recipients)
        raise AppError(502, "The email provider rejected the recipient address.", "smtp_recipient_rejected") from None
    except (smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as error:
        logging.warning("SMTP sender or message was rejected with status %s", error.smtp_code)
        raise AppError(502, "The email provider rejected the sender or message. Verify EMAIL_FROM uses the "
                            "verified talentnation.ai domain.", "smtp_sender_rejected") from None
    except (smtplib.SMTPException, OSError) as error:
        logging.warning("SMTP %s failed: %s", stage, type(error).__name__)
        if stage == "connect":
            raise AppError(502, "PaySplit could not connect to the SMTP server. Check SMTP_HOST, SMTP_PORT "
                                "and SMTP_SECURITY in Render.", "smtp_connect_failed") from None
        raise AppError(502, "The email provider failed while sending. Check the Render logs for the SMTP "
                            "failure stage.", "smtp_send_failed") from None
    finally:
        if server is not None:
            try:
                server.quit()
            except (smtplib.SMTPException, OSError):
                pass
    return {"id": email["Message-ID"]}
