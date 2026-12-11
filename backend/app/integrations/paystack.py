import hashlib
import hmac
import json
from urllib.parse import quote, urlsplit

from .http_client import ProviderRejection, request_json
from ..validation import AppError

ORIGIN = "https://api.paystack.co"
BASE = ORIGIN + "/transaction"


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
    if "insufficient balance" in reason or "insufficient funds" in reason:
        return AppError(400, f"{label} reported an insufficient test transfer balance.")
    recipient_rejected = any(phrase in reason for phrase in (
        "invalid recipient", "invalid transfer recipient", "recipient specified is invalid", "recipient not found",
    ))
    if recipient_rejected:
        code = "payout_recipient_rejected" if status in (None, 400, 404, 422) else None
        return AppError(400, f"{label} rejected the payout recipient. Check the beneficiary's bank details.", code)
    if "invalid bank code" in reason or "cannot resolve account" in reason:
        return AppError(400, f"{label} could not resolve the account. Check that the account number matches the selected test bank.")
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


def test_key(settings):
    key = settings.paystack_key
    if not key.startswith("sk_test_") or key == "sk_test_" or any(c.isspace() for c in key):
        raise AppError(503, "Configure a Paystack test secret key.")
    return key


def request_data(settings, url, payload=None, *, expected=dict, missing_transfer=False):
    key = test_key(settings)
    headers = {"Authorization": "Bearer " + key, "User-Agent": "PaySplit/1.0"}
    try:
        result = request_json(url, headers, payload)
    except ProviderRejection as error:
        if (missing_transfer and error.status_code == 404
                and str(error.detail.get("message", "")).strip().rstrip(".").lower() == "transfer not found"):
            return None
        raise rejection(error.detail, error.status_code) from None
    if result.get("status") is False:
        raise rejection(result)
    if result.get("status") is not True or not isinstance(result.get("data"), expected):
        raise AppError(502, "Paystack could not confirm the request.")
    return result["data"]


def call(settings, endpoint, payload=None):
    return request_data(settings, BASE + endpoint, payload)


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


def banks(settings):
    rows = request_data(settings, ORIGIN + "/bank?country=nigeria&currency=NGN&type=nuban", expected=list)
    banks_by_code = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("active") is not True or row.get("currency") != "NGN":
            continue
        code, name = row.get("code"), row.get("name")
        if isinstance(code, str) and code.isascii() and code.isdigit() and isinstance(name, str) and name:
            banks_by_code[code] = name
    return [{"code": code, "name": name} for code, name in sorted(banks_by_code.items(), key=lambda item: item[1])]


def create_recipient(settings, name, account, bank_code):
    data = request_data(settings, ORIGIN + "/transferrecipient", {
        "type": "nuban", "name": name, "account_number": account, "bank_code": bank_code, "currency": "NGN",
    })
    details, code = data.get("details"), data.get("recipient_code")
    if (data.get("domain") != "test" or data.get("currency") != "NGN" or data.get("active") is not True
            or not isinstance(code, str) or not code.startswith("RCP_") or len(code) <= 4
            or not isinstance(details, dict) or details.get("account_number") != account
            or str(details.get("bank_code")) != bank_code or not isinstance(details.get("bank_name"), str)
            or not details["bank_name"]):
        raise AppError(502, "Paystack returned an invalid test payout recipient.")
    return code, details["bank_name"]


def transfer_details(data, payout):
    if (data.get("domain") != "test" or data.get("currency") != "NGN"
            or data.get("reference") != payout["reference"] or type(data.get("amount")) is not int
            or data["amount"] != payout["amount_minor"] or not isinstance(data.get("status"), str)):
        raise AppError(502, "Paystack returned a transfer that does not match this payout.")
    return data["status"]


def initiate_transfer(settings, payout):
    data = request_data(settings, ORIGIN + "/transfer", {
        "source": "balance", "amount": payout["amount_minor"], "recipient": payout["recipient_code"],
        "currency": "NGN", "reference": payout["reference"], "reason": "PaySplit salary allocation",
    })
    return transfer_details(data, payout)


def verify_transfer(settings, payout):
    path = ORIGIN + "/transfer/verify/" + quote(payout["reference"], safe="")
    data = request_data(settings, path, missing_transfer=True)
    if data is None:
        return None
    status = transfer_details(data, payout)
    recipient = data.get("recipient")
    if not isinstance(recipient, dict) or recipient.get("recipient_code") != payout["recipient_code"]:
        raise AppError(502, "Paystack returned a transfer for a different payout recipient.")
    return status


def webhook_event(settings, raw, signature):
    expected = hmac.new(test_key(settings).encode(), raw, hashlib.sha512).hexdigest()
    if not signature.isascii() or not hmac.compare_digest(signature, expected):
        raise AppError(403, "Invalid Paystack webhook signature.")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise AppError(400, "Invalid Paystack webhook event.") from None
    if not isinstance(payload, dict) or payload.get("event") not in (
        "charge.success", "transfer.success", "transfer.failed", "transfer.reversed"
    ):
        return None
    data = payload.get("data")
    if isinstance(data, dict) and data.get("domain") == "test" and isinstance(data.get("reference"), str):
        return payload["event"], data["reference"]
    return None
