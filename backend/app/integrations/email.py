import logging

from ..validation import AppError
from . import resend, smtp, zeptomail


def configured(settings):
    return smtp.configured(settings) or zeptomail.configured(settings) or resend.configured(settings)


def configuration_error(settings):
    if configured(settings):
        return ""
    if settings.smtp_host and settings.smtp_username and settings.email_from:
        return ("Email confirmation is not configured. Add SMTP_PASSWORD in the server environment "
                "and restart PaySplit.")
    return ("Email confirmation is not configured. Set SMTP_PASSWORD (or RESEND_API_KEY) "
            "and EMAIL_FROM in the server environment, then restart PaySplit.")


def prefer_https(settings):
    if not zeptomail.configured(settings):
        return False
    if settings.email_transport in {"https", "zeptomail"}:
        return True
    if settings.email_transport == "smtp":
        return False
    return settings.on_render


def send_email(settings, recipient, subject, message, idempotency_key):
    if prefer_https(settings):
        try:
            return zeptomail.send_email(settings, recipient, subject, message, idempotency_key)
        except AppError as error:
            if error.code not in {"zeptomail_unreachable", "zeptomail_no_ack"} or not smtp.configured(settings):
                raise
            logging.warning("ZeptoMail HTTPS failed; retrying delivery through SMTP")
    if smtp.configured(settings):
        try:
            return smtp.send_email(settings, recipient, subject, message, idempotency_key)
        except AppError as error:
            if error.code != "smtp_connect_failed" or not zeptomail.configured(settings):
                raise
            logging.warning("SMTP connection failed; retrying delivery through the ZeptoMail HTTPS API")
    if zeptomail.configured(settings):
        return zeptomail.send_email(settings, recipient, subject, message, idempotency_key)
    return resend.send_email(settings, recipient, subject, message, idempotency_key)


def send_receipt(settings, recipient, subject, message, split_id):
    if prefer_https(settings):
        try:
            return zeptomail.send_receipt(settings, recipient, subject, message, split_id)
        except AppError as error:
            if error.code not in {"zeptomail_unreachable", "zeptomail_no_ack"} or not smtp.configured(settings):
                raise
            logging.warning("ZeptoMail HTTPS failed; retrying receipt through SMTP")
    if smtp.configured(settings):
        try:
            return smtp.send_receipt(settings, recipient, subject, message, split_id)
        except AppError as error:
            if error.code != "smtp_connect_failed" or not zeptomail.configured(settings):
                raise
            logging.warning("SMTP connection failed; retrying receipt through the ZeptoMail HTTPS API")
    if zeptomail.configured(settings):
        return zeptomail.send_receipt(settings, recipient, subject, message, split_id)
    return resend.send_receipt(settings, recipient, subject, message, split_id)
