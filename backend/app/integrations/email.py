from . import resend, smtp


def configured(settings):
    return smtp.configured(settings) or resend.configured(settings)


def send_email(settings, recipient, subject, message, idempotency_key):
    if smtp.configured(settings):
        return smtp.send_email(settings, recipient, subject, message, idempotency_key)
    return resend.send_email(settings, recipient, subject, message, idempotency_key)


def send_receipt(settings, recipient, subject, message, split_id):
    if smtp.configured(settings):
        return smtp.send_receipt(settings, recipient, subject, message, split_id)
    return resend.send_receipt(settings, recipient, subject, message, split_id)
