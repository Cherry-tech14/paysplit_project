import hashlib
import hmac
import json
import time
from urllib.parse import quote, urlencode, urlsplit
from uuid import uuid4

from .http_client import ProviderRejection, request_json
from ..validation import AppError


BASE_URL = "https://hepaid-be-dev-14573850302.europe-west1.run.app/v1"
MIN_CHECKOUT_MINOR = 2_000
TRANSFER_STATUSES = {"Pending", "Processing", "Succeeded", "Failed", "Reversed"}


def test_key(settings):
    key = settings.hepaid_key
    if (not key.startswith("hp_") or "_sk_" not in key or any(character.isspace() for character in key)):
        raise AppError(503, "Configure a HePaid secret key.")
    if key.startswith("hp_live_sk_") and "hepaid-be-dev" in settings.hepaid_base_url:
        raise AppError(503, "This HePaid base URL only accepts test keys. Configure the HePaid test secret key.")
    return key


def rejection(detail, status=None):
    error = detail.get("error") if isinstance(detail, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    label = f"HePaid (HTTP {status})" if status else "HePaid"
    if status == 429 or code == "rate_limited":
        return AppError(429, f"{label} received too many requests. Wait a minute before retrying.")
    if status == 401 or code == "unauthorized":
        return AppError(503, f"{label} could not authenticate PaySplit. Check HEPAID_SECRET_KEY and restart the server.")
    if code == "secret_key_required":
        return AppError(503, f"{label} requires a secret key for this action.")
    if code == "identity_required":
        return AppError(400, "HePaid needs a BVN or NIN before it can reserve a salary account.")
    if code == "virtual_accounts_not_available_for_split":
        return AppError(400, "This HePaid organization cannot reserve virtual accounts in its current settlement mode.")
    if code == "insufficient_balance":
        return AppError(400, f"{label} reported an insufficient payout balance.")
    if code == "invalid_recipient":
        return AppError(400, f"{label} could not resolve that bank account. Check the account number and bank.")
    if code == "duplicate_reference":
        return AppError(409, f"{label} already has a transaction with this reference.")
    if code == "not_found":
        return AppError(404, f"{label} could not find that record.")
    if code in {"validation_failed", "no_gateway_available", "gateway_refused"}:
        return AppError(400, f"{label} declined the request. Check the payment details and test-mode configuration.")
    if code in {"idempotency_in_progress", "idempotency_key_reused", "idempotency_key_required"}:
        return AppError(409, f"{label} is still processing an earlier request. Refresh and try again.")
    return AppError(400, f"{label} declined the request. Check the details and try again.")


def request_data(settings, path, payload=None, *, expected=dict, method="GET", idempotency_key=None,
                 missing=False):
    key = test_key(settings)
    headers = {"Authorization": "Bearer " + key, "User-Agent": "PaySplit/1.0"}
    if method != "GET":
        headers["Idempotency-Key"] = idempotency_key or str(uuid4())
    url = settings.hepaid_base_url.rstrip("/") + path
    try:
        result = request_json(url, headers, payload)
    except ProviderRejection as error:
        if missing and error.status_code == 404:
            return None
        raise rejection(error.detail, error.status_code) from None
    if result.get("success") is not True:
        raise rejection(result)
    data = result.get("data")
    if not isinstance(data, expected):
        raise AppError(502, "HePaid could not confirm the request.")
    return data


def valid_https(url):
    try:
        address = urlsplit(url if isinstance(url, str) else "")
    except ValueError:
        return False
    return address.scheme == "https" and bool(address.hostname) and bool(address.path.strip("/"))


def checkout(settings, email, amount_minor, reference):
    if amount_minor < MIN_CHECKOUT_MINOR:
        raise AppError(400, "Enter a pay-in amount of at least ₦20.00.")
    payload = {
        "reference": reference,
        "amount": amount_minor,
        "currency": "NGN",
        "customer": {"email": email},
        "description": "PaySplit wallet payment",
    }
    callback = settings.hepaid_callback_url or settings.checkout_return_url
    if callback:
        payload["callbackUrl"] = callback
    data = request_data(settings, "/transactions", payload, method="POST",
                        idempotency_key="paysplit-checkout-" + reference)
    url = data.get("checkoutUrl")
    if (not isinstance(url, str) or not valid_https(url) or data.get("reference") != reference
            or data.get("status") != "Pending"):
        raise AppError(502, "HePaid returned an invalid checkout link.")
    return url


def verify(settings, reference, email, amount_minor):
    data = request_data(settings, "/transactions/" + quote(reference, safe="") + "/verify", {}, method="POST",
                        idempotency_key="paysplit-verify-" + str(uuid4()))
    customer = data.get("customer")
    if (data.get("status") != "Succeeded" or data.get("reference") != reference
            or data.get("currency") != "NGN" or data.get("amountPaid") != amount_minor
            or not isinstance(customer, dict)
            or str(customer.get("email", "")).strip().lower() != email.strip().lower()):
        raise AppError(409, "HePaid has no matching confirmed NGN payment for this checkout.")
    return data


def transaction(settings, reference, *, missing=False):
    return request_data(settings, "/transactions/" + quote(reference, safe=""), missing=missing)


def verify_salary(settings, reference):
    data = transaction(settings, reference)
    if (data.get("source") != "VirtualAccount" or data.get("status") != "Succeeded"
            or data.get("currency") != "NGN" or type(data.get("amountPaid")) is not int
            or not 0 < data["amountPaid"] <= 10_000_000_000
            or not isinstance(data.get("virtualAccountId"), str) or not data["virtualAccountId"]):
        raise AppError(409, "HePaid has no matching confirmed NGN salary deposit for this reference.")
    fee = data.get("fee")
    return (data["virtualAccountId"], None, data["amountPaid"], data.get("paidAt") or data.get("createdAt"),
            fee if type(fee) is int and 0 <= fee <= data["amountPaid"] else None)


def virtual_account_transactions(settings, reference, *, page=1, page_size=100):
    query = urlencode({"page": page, "pageSize": page_size})
    data = request_data(
        settings,
        "/virtual-accounts/" + quote(reference, safe="") + "/transactions?" + query,
    )
    items = data.get("items")
    if not isinstance(items, list):
        raise AppError(502, "HePaid returned an invalid salary transaction list.")
    return items


def dedicated_account(settings, member, uid):
    identity_number = settings.hepaid_identity_number
    if not identity_number:
        raise AppError(503, "HePaid salary accounts need HEPAID_TEST_IDENTITY_NUMBER in the test environment.")
    payload = {
        "reference": "paysplit-salary-" + uid,
        "customer": {"email": member["email"], "name": member["name"], "externalId": uid},
        "accountName": member["name"],
        "currency": "NGN",
        "identity": {"type": settings.hepaid_identity_type, "number": identity_number},
        "metadata": {"paySplitUserId": uid},
    }
    idempotency_key = "paysplit-salary-account-" + hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()
    ).hexdigest()[:24]
    data = request_data(settings, "/virtual-accounts", payload, method="POST",
                        idempotency_key=idempotency_key)
    customer = data.get("customer")
    accounts = data.get("accounts")
    if (data.get("status") != "Active" or data.get("currency") != "NGN"
            or not isinstance(data.get("id"), str) or not data["id"]
            or not isinstance(customer, dict) or not isinstance(customer.get("id"), str)
            or not isinstance(accounts, list) or not accounts):
        raise AppError(502, "HePaid returned an invalid virtual account.")
    account = accounts[0]
    if (not isinstance(account, dict) or not isinstance(account.get("accountNumber"), str)
            or not account["accountNumber"] or not isinstance(account.get("bankName"), str) or not account["bankName"]):
        raise AppError(502, "HePaid returned an invalid virtual account.")
    return (customer["id"], data["id"], account["accountNumber"],
            account.get("accountName") or data.get("accountName") or member["name"], account["bankName"])


def banks(settings):
    rows = request_data(settings, "/banks?" + urlencode({"currency": "NGN"}), expected=list)
    result = {}
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("code"), str) and row["code"].isdigit() and isinstance(row.get("name"), str):
            result[row["code"]] = row["name"]
    return [{"code": code, "name": name} for code, name in sorted(result.items(), key=lambda item: item[1])]


def resolve_details(settings, account, bank_code):
    query = urlencode({"currency": "NGN", "bankCode": bank_code, "accountNumber": account})
    data = request_data(settings, "/banks/resolve?" + query)
    if (data.get("accountNumber") != account or str(data.get("bankCode")) != bank_code
            or not isinstance(data.get("accountName"), str) or not data["accountName"].strip()):
        raise AppError(400, "The bank could not confirm this account. Check the selected bank and account number.")
    return data["accountName"].strip(), data.get("bankName") if isinstance(data.get("bankName"), str) else ""


def resolve_account(settings, account, bank_code):
    return resolve_details(settings, account, bank_code)[0]


def create_recipient(settings, name, account, bank_code):
    owner, bank_name = resolve_details(settings, account, bank_code)
    if owner != name:
        raise AppError(409, "Look up this account again and confirm the returned account name.")
    return "HEPAID", bank_name or bank_code


def transfer_details(data, payout):
    if (data.get("reference") != payout["reference"] or data.get("currency") != "NGN"
            or type(data.get("amount")) is not int or data["amount"] != payout["amount_minor"]
            or data.get("status") not in TRANSFER_STATUSES):
        raise AppError(502, "HePaid returned a transfer that does not match this payout.")
    recipient = data.get("recipient")
    if (isinstance(recipient, dict) and payout["account_number"]
            and recipient.get("accountNumber") != payout["account_number"]):
        raise AppError(502, "HePaid returned a transfer for a different payout recipient.")
    return data["status"].lower()


def initiate_transfer(settings, payout):
    if not all((payout["bank_code"], payout["account_number"], payout["account_name"])):
        raise AppError(400, "This beneficiary needs full bank details before HePaid can pay it.")
    data = request_data(settings, "/transfers", {
        "reference": payout["reference"], "amount": payout["amount_minor"], "currency": "NGN",
        "recipient": {"bankCode": payout["bank_code"], "accountNumber": payout["account_number"],
                      "accountName": payout["account_name"]},
        "narration": payout["narration"] or "PaySplit salary allocation",
        "metadata": {"paySplitTransactionId": payout["transaction_id"]},
    }, method="POST", idempotency_key="paysplit-payout-" + payout["reference"])
    return transfer_details(data, payout)


def verify_transfer(settings, payout):
    data = request_data(settings, "/transfers/" + quote(payout["reference"], safe=""), missing=True)
    return None if data is None else transfer_details(data, payout)


def webhook_event(settings, raw, signature):
    secret = settings.hepaid_webhook_secret
    if not secret:
        raise AppError(503, "HePaid webhooks need HEPAID_WEBHOOK_SECRET.")
    parts = dict(part.split("=", 1) for part in signature.split(",") if "=" in part)
    timestamp, digest = parts.get("t", ""), parts.get("v1", "")
    if not timestamp.isdigit() or not digest:
        raise AppError(403, "Invalid HePaid webhook signature.")
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(digest, expected) or abs(time.time() - int(timestamp)) > 300:
        raise AppError(403, "Invalid HePaid webhook signature.")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise AppError(400, "Invalid HePaid webhook event.") from None
    if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
        return None
    if settings.hepaid_key.startswith("hp_test_sk_") and payload.get("mode") != "Test":
        return None
    data = payload.get("data")
    if payload["type"] == "virtual_account.credited":
        transaction_data = data.get("transaction") if isinstance(data, dict) else None
        reference = transaction_data.get("reference") if isinstance(transaction_data, dict) else None
        return ("salary.charge", reference) if isinstance(reference, str) and reference else None
    if not isinstance(data, dict):
        return None
    reference = data.get("reference")
    if not isinstance(reference, str) or not reference:
        return None
    kind = {
        "payment.succeeded": "charge.success",
        "transfer.succeeded": "transfer.success",
        "transfer.failed": "transfer.failed",
        "transfer.reversed": "transfer.reversed",
    }.get(payload["type"])
    return (kind, reference) if kind else None


def configured(settings):
    return bool(settings.hepaid_key)
