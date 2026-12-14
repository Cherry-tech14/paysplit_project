from . import resend, smtp


def configured(settings):
    return smtp.configured(settings) or resend.configured(settings)


def configuration_error(settings):
    if configured(settings):
        return ""
    if settings.smtp_host and settings.smtp_username and settings.email_from:
        return ("Email confirmation is not configured. Add SMTP_PASSWORD in the server environment "
                "and restart PaySplit.")
    return ("Email confirmation is not configured. Set SMTP_PASSWORD (or RESEND_API_KEY) "
            "and EMAIL_FROM in the server environment, then restart PaySplit.")


def send_email(settings, recipient, subject, message, idempotency_key):
    if smtp.configured(settings):
        return smtp.send_email(settings, recipient, subject, message, idempotency_key)
    return resend.send_email(settings, recipient, subject, message, idempotency_key)


def send_receipt(settings, recipient, subject, message, split_id):
    if smtp.configured(settings):
        return smtp.send_receipt(settings, recipient, subject, message, split_id)
    return resend.send_receipt(settings, recipient, subject, message, split_id)
