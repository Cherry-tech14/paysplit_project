from . import auth, validation
from .database import transaction as write_transaction
from .integrations import paystack
from .models import audit, beneficiary, split_rule, transaction, user, wallet
from .services import kyc_service, notification_service, payment_service, payout_service, salary_splits, split_engine


def profile(req):
    balances = wallet.summary(req.db, req.uid)
    verification = kyc_service.status(req.db, req.uid, req.settings)
    return 200, {
        "user": user.public(req.user),
        "kyc": verification["kyc"],
        "verification": verification,
        "balance": balances["balance"],
        "wallet": balances,
        "hasSavingsWallet": wallet.savings_exists(req.db, req.uid),
        "beneficiaries": beneficiary.list_for_user(req.db, req.uid),
        "rules": split_rule.list_for_user(req.db, req.uid),
        "transactions": transaction.history(req.db, req.uid),
        "upcomingSplit": salary_splits.upcoming(req.db, req.uid) if req.settings.paystack_key else None,
        "unreadNotifications": notification_service.unread_count(req.db, req.uid),
        "features": {**req.settings.public_features(), "kyc": verification["mode"]},
    }


def balances(req):
    return 200, wallet.summary(req.db, req.uid)


def create_savings_wallet(req):
    with write_transaction(req.db):
        created = wallet.open_savings(req.db, req.uid)
        if created:
            audit.record(req.db, req.uid, "savings_wallet_created")
    return (201 if created else 200), {"created": created}


def list_beneficiaries(req):
    return 200, beneficiary.list_for_user(req.db, req.uid)


def add_beneficiary(req):
    data = req.data
    if "bankCode" not in data:
        return 201, beneficiary.create(req.db, req.uid, *validation.beneficiary_fields(data))
    name = validation.text_field(data, "name", "beneficiary name", 80)
    account = validation.account_number(data)
    code, bank = paystack.create_recipient(req.settings, name, account, validation.bank_code(data))
    return 201, beneficiary.create(req.db, req.uid, name, bank, account, recipient_code=code)


def link_beneficiary(req):
    beneficiary_id = validation.text_field(req.data, "beneficiaryId", "saved beneficiary")
    item = beneficiary.find(req.db, req.uid, beneficiary_id)
    if item is None:
        raise validation.AppError(404, "Beneficiary not found.")
    if item["payoutLinked"]:
        return 200, {"payoutLinked": True}
    account = validation.account_number(req.data)
    if account[-4:] != item["account"][-4:]:
        raise validation.AppError(400, "Enter the account number ending in the beneficiary's saved digits.")
    code, bank = paystack.create_recipient(req.settings, item["name"], account, validation.bank_code(req.data))
    beneficiary.link_payout(req.db, req.uid, beneficiary_id, bank, code)
    return 200, {"payoutLinked": True}


def list_banks(req):
    return 200, paystack.banks(req.settings)


def refresh_payouts(req):
    paystack.test_key(req.settings)
    return 200, payout_service.process_pending(req.db, req.settings, uid=req.uid)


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
    fields = validation.rule_fields(data)
    with write_transaction(req.db):
        if fields[1] == "savings":
            wallet.open_savings(req.db, req.uid)
        rule = split_rule.create(req.db, req.uid, *fields, beneficiary_id=beneficiary_id)
        audit.record(req.db, req.uid, "rule_created", rule["id"])
        return 201, rule


def remove_rule(req):
    with write_transaction(req.db):
        removed = split_rule.remove(req.db, req.uid, req.resource_id)
        if removed:
            audit.record(req.db, req.uid, "rule_removed", req.resource_id)
        return 200, {"ok": removed}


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


def list_notifications(req):
    return 200, notification_service.latest(req.db, req.uid)


def read_notifications(req):
    notification_service.mark_read(req.db, req.uid)
    return 200, {"ok": True}


def export_account(req):
    _, data = profile(req)
    data["notifications"] = notification_service.latest(req.db, req.uid, limit=-1)
    data["auditEvents"] = audit.history(req.db, req.uid)
    return 200, data


ROUTES = {
    ("POST", "/api/register"): auth.register,
    ("POST", "/api/login"): auth.login,
    ("POST", "/api/resend-confirmation"): auth.resend_confirmation,
    ("POST", "/api/logout"): auth.logout,
    ("DELETE", "/api/account"): auth.delete_account,
    ("GET", "/api/account/export"): export_account,
    ("GET", "/api/me"): profile,
    ("GET", "/api/wallets"): balances,
    ("POST", "/api/wallets/savings"): create_savings_wallet,
    ("GET", "/api/beneficiaries"): list_beneficiaries,
    ("POST", "/api/beneficiaries"): add_beneficiary,
    ("POST", "/api/beneficiaries/link"): link_beneficiary,
    ("GET", "/api/banks"): list_banks,
    ("POST", "/api/payouts/refresh"): refresh_payouts,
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
    ("GET", "/api/notifications"): list_notifications,
    ("POST", "/api/notifications/read"): read_notifications,
}
