from urllib.parse import quote, urlsplit

from .http_client import request_json
from ..validation import AppError

BASE = "https://api.paystack.co/transaction"


def call(settings, endpoint, payload=None):
    if not settings.paystack_key.startswith("sk_test_"):
        raise AppError(503, "Configure a Paystack test secret key to use checkout.")
    result = request_json(BASE + endpoint, {"Authorization": "Bearer " + settings.paystack_key}, payload)
    if result.get("status") is not True or not isinstance(result.get("data"), dict):
        raise AppError(502, "Paystack could not confirm the request.")
    return result["data"]


def checkout(settings, email, amount_minor, reference):
    payload = {"email": email, "amount": amount_minor, "currency": "NGN", "reference": reference}
    if settings.checkout_return_url:
        payload["callback_url"] = settings.checkout_return_url
    data = call(settings, "/initialize", payload)
    url = data.get("authorization_url", "")
    address = urlsplit(url)
    if address.scheme != "https" or address.hostname != "checkout.paystack.com" or data.get("reference") != reference:
        raise AppError(502, "Paystack returned an invalid checkout link.")
    return url


def verify(settings, reference, email, amount_minor):
    data = call(settings, "/verify/" + quote(reference, safe=""))
    customer = data.get("customer") or {}
    if (data.get("status") != "success" or data.get("reference") != reference
            or data.get("currency") != "NGN" or data.get("amount") != amount_minor
            or str(customer.get("email", "")).lower() != email):
        raise AppError(409, "This checkout has no matching successful NGN payment.")
