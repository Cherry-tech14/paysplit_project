from . import hepaid, paystack
from ..validation import AppError


def _select(settings, provider):
    if provider == "hepaid" and hepaid.configured(settings):
        return hepaid
    if provider == "paystack" and paystack.configured(settings):
        return paystack
    raise AppError(503, "Configure the payment provider before using this feature.")


def for_checkout(settings):
    return _select(settings, settings.payment_provider)


def for_salary(settings):
    return _select(settings, settings.salary_provider)


def for_payout(settings):
    return _select(settings, settings.payout_provider)


def for_provider(settings, provider):
    return _select(settings, provider)
