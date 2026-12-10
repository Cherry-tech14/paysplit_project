from . import auth, validation
from .models import beneficiary, split_rule, transaction, user, wallet
from .services import kyc_service, notification_service, payment_service, salary_splits, split_engine


def profile(req):
    balances = wallet.summary(req.db, req.uid)
    verification = kyc_service.status(req.db, req.uid, req.settings)
    return 200, {
        "user": user.public(req.user),
        "kyc": verification["kyc"],
        "verification": verification,
        "balance": balances["balance"],
        "wallet": balances,
        "beneficiaries": beneficiary.list_for_user(req.db, req.uid),
        "rules": split_rule.list_for_user(req.db, req.uid),
        "transactions": transaction.history(req.db, req.uid),
        "upcomingSplit": salary_splits.upcoming(req.db, req.uid) if req.settings.paystack_key else None,
        "features": {**req.settings.public_features(), "kyc": verification["mode"]},
    }


def balances(req):
    return 200, wallet.summary(req.db, req.uid)


def list_beneficiaries(req):
    return 200, beneficiary.list_for_user(req.db, req.uid)


def add_beneficiary(req):
    return 201, beneficiary.create(req.db, req.uid, *validation.beneficiary_fields(req.data))


def kyc_status(req):
    return 200, kyc_service.status(req.db, req.uid, req.settings)


def start_kyc(req):
    return 200, kyc_service.start(req.db, req.user, req.settings)


def refresh_kyc(req):
    return 200, kyc_service.refresh(req.db, req.uid, req.settings)


def verify_demo(req):
    return 200, kyc_service.demo_verify(req.db, req.uid, req.settings)


def list_rules(req):
    return 200, split_rule.list_for_user(req.db, req.uid)


def add_rule(req):
    data = req.data
    beneficiary_id = None
    if "beneficiaryId" in data:
        if data.get("type") == "savings":
            if data["beneficiaryId"] is not None:
                raise validation.AppError(400, "Savings rules use the savings wallet.")
            destination = "Savings"
        else:
            beneficiary_id = validation.text_field(data, "beneficiaryId", "saved beneficiary")
            destination = beneficiary.name_for_user(req.db, req.uid, beneficiary_id)
            if destination is None:
                raise validation.AppError(400, "Choose a beneficiary from your saved list.")
        name = data.get("name", "")
        data = {**data, "name": destination if isinstance(name, str) and not name.strip() else name,
                "destination": destination}
    return 201, split_rule.create(req.db, req.uid, *validation.rule_fields(data), beneficiary_id=beneficiary_id)


def remove_rule(req):
    return 200, {"ok": split_rule.remove(req.db, req.uid, req.resource_id)}


def run_split(req):
    return 201, split_engine.run(req.db, req.settings, req.uid, *validation.split_fields(req.data))


def simulate_payin(req):
    result = payment_service.simulate(req, *validation.payin_fields(req.data))
    return (200 if result["duplicate"] else 201), result


def begin_checkout(req):
    amount = validation.minor_units(req.data.get("amount"), "pay-in amount", 100_000_000)
    auto_split = req.data.get("autoSplit", False)
    if not isinstance(auto_split, bool):
        raise validation.AppError(400, "Choose whether to split this salary automatically.")
    return 201, payment_service.begin_checkout(req, amount, auto_split)


def confirm_checkout(req):
    reference = validation.text_field(req.data, "reference", "checkout reference", 120)
    result = payment_service.confirm_checkout(req, reference)
    return (200 if result["duplicate"] else 201), result


def list_transactions(req):
    return 200, transaction.history(req.db, req.uid)


def receipt(req):
    result = transaction.split_receipt(req.db, req.uid, req.resource_id)
    if not result:
        raise validation.AppError(404, "Split receipt not found.")
    return 200, result


def email_receipt(req):
    split_id = validation.text_field(req.data, "splitId", "split ID")
    return 200, notification_service.email_receipt(req, split_id)


ROUTES = {
    ("POST", "/api/register"): auth.register,
    ("POST", "/api/login"): auth.login,
    ("POST", "/api/resend-confirmation"): auth.resend_confirmation,
    ("POST", "/api/logout"): auth.logout,
    ("GET", "/api/me"): profile,
    ("GET", "/api/wallets"): balances,
    ("GET", "/api/beneficiaries"): list_beneficiaries,
    ("POST", "/api/beneficiaries"): add_beneficiary,
    ("GET", "/api/kyc"): kyc_status,
    ("POST", "/api/kyc/start"): start_kyc,
    ("POST", "/api/kyc/refresh"): refresh_kyc,
    ("POST", "/api/kyc/demo-verify"): verify_demo,
    ("GET", "/api/rules"): list_rules,
    ("POST", "/api/rules"): add_rule,
    ("DELETE", "/api/rules/{id}"): remove_rule,
    ("POST", "/api/split"): run_split,
    ("POST", "/api/pay-in"): simulate_payin,
    ("POST", "/api/payments/checkout"): begin_checkout,
    ("POST", "/api/payments/confirm"): confirm_checkout,
    ("GET", "/api/transactions"): list_transactions,
    ("GET", "/api/receipts/{id}"): receipt,
    ("POST", "/api/receipts/email"): email_receipt,
}
