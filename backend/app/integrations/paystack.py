from urllib.parse import quote, urlsplit

from .http_client import ProviderRejection, request_json
from ..validation import AppError

BASE = "https://api.paystack.co/transaction"


def rejection(detail, status=None):
    # Classify only the provider's reason. Raw messages can echo customer or credential data.
    reason = " ".join(value.lower() for value in (detail.get("code"), detail.get("message"))
                      if isinstance(value, str)).replace("_", " ")
    label = f"Paystack (HTTP {status})" if status else "Paystack"
    if status == 429:
        return AppError(429, f"{label} received too many requests. Wait a minute before retrying.")
    if status == 401 or "invalid key" in reason or "invalid api key" in reason:
        return AppError(503, f"{label} could not authenticate PaySplit. Copy the current Test Secret Key "
                        "into PAYSTACK_TEST_SECRET_KEY in backend/.env, reload the file, and restart the server.")
    if "currency" in reason:
        return AppError(400, f"{label} declined the currency. This wallet uses NGN. "
                        "Check that your Paystack test business accepts NGN.")
    if status == 403:
        return AppError(503, f"{label} denied API access. Check this server's access to api.paystack.co "
                        "and the API restrictions on the business that issued your test key.")
    if "email" in reason:
        return AppError(400, f"{label} rejected the customer email. Check the address in PaySplit Settings.")
    if "amount" in reason:
        return AppError(400, f"{label} rejected the amount. Try entering 1000 for a ₦1,000 test payment.")
    if "callback" in reason:
        return AppError(400, f"{label} rejected the return URL. Clear PAYSTACK_CALLBACK_URL for a local test "
                        "or enter your full dashboard URL, then reload the settings and restart the server.")
    if "reference" in reason:
        return AppError(400, f"{label} rejected the transaction reference. Open a new test checkout "
                        "and confirm the reference from that payment.")
    return AppError(400, f"{label} declined the request. Check the payment details and your business's "
                    "test-mode settings. If it persists, give Paystack support the time of the attempt.")


def call(settings, endpoint, payload=None):
    key = settings.paystack_key
    if not key.startswith("sk_test_") or key == "sk_test_" or any(c.isspace() for c in key):
        raise AppError(503, "Configure a Paystack test secret key to use checkout.")
    headers = {"Authorization": "Bearer " + key, "User-Agent": "PaySplit/1.0"}
    try:
        result = request_json(BASE + endpoint, headers, payload)
    except ProviderRejection as error:
        raise rejection(error.detail, error.status_code) from None
    if result.get("status") is False:
        raise rejection(result)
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
