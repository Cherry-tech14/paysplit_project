from . import admin, auth, validation
from .database import transaction as write_transaction
from .integrations import gateway
from .models import audit, beneficiary, split_rule, transaction, user, wallet
from .services import (beneficiary_service, documents, kyc_service, notification_service, payment_service, payout_service,
                       profile_service, regions, salary_accounts, salary_splits, split_engine, wallet_service)


def profile(req):
    balances = wallet.summary(req.db, req.uid)
    verification = kyc_service.status(req.db, req.uid, req.settings)
    return 200, {
        "user": user.public(req.user),
        "profile": user.onboarding(req.user),
        "kyc": verification["kyc"],
        "verification": verification,
        "regions": regions.public(req.settings),
        "balance": balances["balance"],
        "wallet": balances,
        "hasSavingsWallet": wallet.savings_exists(req.db, req.uid),
        "wallets": wallet.list_for_user(req.db, req.uid),
        "salary": salary_accounts.summary(req.db, req.settings, req.user),
        "beneficiaries": beneficiary.list_for_user(req.db, req.uid),
        "rules": split_rule.list_for_user(req.db, req.uid),
        "transactions": transaction.history(req.db, req.uid),
        "splitHistory": transaction.split_history(req.db, req.uid, limit=5),
        "upcomingSplit": (salary_splits.upcoming(req.db, req.uid)
                          if req.settings.payment_provider in {"paystack", "hepaid"} else None),
        "unreadNotifications": notification_service.unread_count(req.db, req.uid),
        "features": {**req.settings.public_features(), "kyc": verification["mode"]},
    }


def balances(req):
    return 200, wallet.summary(req.db, req.uid)


def update_profile(req):
    return 200, profile_service.update(req)


def open_salary_account(req):
    created, account = salary_accounts.provision(req.db, req.settings, req.uid)
    status = 201 if created else (200 if account["status"] == "active" else 202)
    return status, account


def run_now(req):
    return 200, salary_accounts.run_now(req)


def sync_salary(req):
    return 200, salary_accounts.sync_hepaid(req.db, req.settings, req.uid)


def review_split(req):
    return 200, salary_accounts.review(req)


def split_history(req):
    page = validation.whole_number(req.data.get("page", 1), 1, 100_000, "page")
    results = transaction.split_history(req.db, req.uid, offset=(page - 1) * 50)
    return 200, {"splits": results[:50], "hasMore": len(results) > 50}


def wallet_detail(req):
    row = wallet.find(req.db, req.uid, req.resource_id)
    if not row:
        raise validation.AppError(404, "Wallet not found.")
    rule = split_rule.for_destination(req.db, req.uid, row["id"], None)
    return 200, {**wallet.details(req.db, row), **wallet.activity_totals(req.db, row),
                 "rule": split_rule.find(req.db, req.uid, rule["id"]) if rule else None,
                 "activity": transaction.history(req.db, req.uid, {"walletId": row["id"]}, limit=5)}


def save_wallet(req):
    fields = validation.wallet_fields(req.data, legacy=req.settings.legacy_demo)
    with write_transaction(req.db):
        item = wallet.save(req.db, req.uid, *fields, wallet_id=req.resource_id or None)
        if not item:
            raise validation.AppError(404, "Wallet not found.")
        audit.record(req.db, req.uid, "wallet_updated" if req.resource_id else "wallet_created", item["id"])
    return (200 if req.resource_id else 201), item


def return_funds(req):
    result = wallet_service.return_funds(req)
    return (200 if result["duplicate"] else 201), result


def create_savings_wallet(req):
    with write_transaction(req.db):
        created = wallet.open_savings(req.db, req.uid)
        if created:
            audit.record(req.db, req.uid, "savings_wallet_created")
    return (201 if created else 200), {"created": created}


def list_beneficiaries(req):
    return 200, beneficiary.list_for_user(req.db, req.uid)


def beneficiary_detail(req):
    return 200, beneficiary_service.details(req)


def resolve_beneficiary(req):
    return 200, beneficiary_service.resolve(req)


def delete_beneficiary(req):
    with write_transaction(req.db):
        if not beneficiary.remove(req.db, req.uid, req.resource_id):
            raise validation.AppError(404, "Beneficiary not found.")
        audit.record(req.db, req.uid, "beneficiary_removed", req.resource_id)
    return 200, {"ok": True}


def link_beneficiary(req):
    if not req.settings.legacy_demo:
        raise validation.AppError(400, "Open the Beneficiary details to look up and confirm the bank account.")
    beneficiary_id = validation.text_field(req.data, "beneficiaryId", "saved beneficiary")
    item = beneficiary.find(req.db, req.uid, beneficiary_id)
    if item is None:
        raise validation.AppError(404, "Beneficiary not found.")
    if item["payoutLinked"]:
        return 200, {"payoutLinked": True}
    account = validation.account_number(req.data)
    if account[-4:] != item["account"][-4:]:
        raise validation.AppError(400, "Enter the account number ending in the beneficiary's saved digits.")
    code, bank = gateway.for_payout(req.settings).create_recipient(
        req.settings, item["name"], account, validation.bank_code(req.data)
    )
    with write_transaction(req.db):
        if not beneficiary.find(req.db, req.uid, beneficiary_id):
            raise validation.AppError(404, "Beneficiary not found.")
        if beneficiary.link_payout(req.db, req.uid, beneficiary_id, bank, code):
            audit.record(req.db, req.uid, "beneficiary_payout_linked", beneficiary_id)
    return 200, {"payoutLinked": True}


def list_banks(req):
    return 200, gateway.for_payout(req.settings).banks(req.settings)


def refresh_payouts(req):
    gateway.for_payout(req.settings).test_key(req.settings)
    return 200, payout_service.process_pending(req.db, req.settings, uid=req.uid)


def kyc_status(req):
    return 200, kyc_service.status(req.db, req.uid, req.settings)


def start_kyc(req):
    require_kyc_profile(req)
    select_identity_method(req)
    return 200, kyc_service.start(req.db, req.user, req.settings)


def refresh_kyc(req):
    return 200, kyc_service.refresh(req.db, req.uid, req.settings)


def verify_demo(req):
    require_kyc_profile(req)
    if not req.settings.legacy_demo and req.data.get("sampleIdentifier") != "00000000000":
        raise validation.AppError(400, "Enter the sample identifier 00000000000 to complete demo verification.")
    select_identity_method(req)
    return 200, kyc_service.demo_verify(req.db, req.uid, req.settings)


def require_kyc_profile(req):
    if not req.settings.legacy_demo and not (req.user["country"] in regions.supported(req.settings) and req.user["phone"]):
        raise validation.AppError(403, "Save your country and phone number before starting verification.")


def select_identity_method(req):
    if not req.settings.legacy_demo or "method" in req.data:
        method = req.data.get("method", req.user["identity_method"])
        kyc_service.choose_method(req.db, req.uid, req.settings, method)


def list_rules(req):
    return 200, split_rule.list_for_user(req.db, req.uid)


def rule_detail(req):
    item = split_rule.find(req.db, req.uid, req.resource_id)
    if not item:
        raise validation.AppError(404, "Split rule not found.")
    return 200, {**item, "activity": transaction.history(req.db, req.uid, {"ruleId": item["id"]}, limit=5)}


def rule_destination(req, data):
    wallet_id, beneficiary_id = data.get("walletId"), data.get("beneficiaryId")
    if wallet_id is not None and beneficiary_id is not None:
        raise validation.AppError(400, "Choose one Wallet or Beneficiary.")
    if data.get("type") == "savings" and (not req.settings.legacy_demo or beneficiary_id is not None):
        raise validation.AppError(400, "Choose a fixed amount or percentage.")
    if data.get("type") == "savings" and wallet_id is None:
        wallet.open_savings(req.db, req.uid)
        wallet_id = "savings-" + req.uid
    if wallet_id is not None:
        wallet_id = validation.text_field({"walletId": wallet_id}, "walletId", "Wallet")
        item = wallet.find(req.db, req.uid, wallet_id)
        if item:
            return wallet_id, None, item["name"]
        raise validation.AppError(400, "Choose one of your Wallets.")
    if beneficiary_id is not None:
        beneficiary_id = validation.text_field(data, "beneficiaryId", "Beneficiary")
        destination = beneficiary.name_for_user(req.db, req.uid, beneficiary_id)
        if destination:
            return None, beneficiary_id, destination
        raise validation.AppError(400, "Choose a beneficiary from your saved list.")
    if not req.settings.legacy_demo:
        raise validation.AppError(400, "Choose one Wallet or Beneficiary.")
    return None, None, data.get("destination")


def add_rule(req):
    with write_transaction(req.db):
        wallet_id, beneficiary_id, destination = rule_destination(req, req.data)
        if split_rule.for_destination(req.db, req.uid, wallet_id, beneficiary_id):
            raise validation.AppError(409, "This destination already has a split rule. Edit its existing rule.")
        name = req.data.get("name", "")
        if req.settings.legacy_demo and destination and isinstance(name, str) and not name.strip():
            name = destination
        fields = validation.rule_fields({**req.data, "name": name, "destination": destination}, legacy=req.settings.legacy_demo)
        active = rule_is_active(req, beneficiary_id, default=req.settings.legacy_demo)
        rule = split_rule.create(req.db, req.uid, *fields, beneficiary_id=beneficiary_id, wallet_id=wallet_id, active=active)
        audit.record(req.db, req.uid, "rule_created", rule["id"])
        if active:
            audit.record(req.db, req.uid, "rule_activated", rule["id"])
        return 201, rule


def update_rule(req):
    with write_transaction(req.db):
        rule = split_rule.find(req.db, req.uid, req.resource_id)
        if not rule:
            raise validation.AppError(404, "Split rule not found.")
        if rule["archived"]:
            raise validation.AppError(409, "Edit the destination's current rule in place of the archived rule.")
        if any(key in req.data and req.data[key] != rule[key] for key in ("walletId", "beneficiaryId")):
            raise validation.AppError(400, "Edit this rule from its current destination.")
        values = {**rule, **req.data, "destination": rule["destination"]}
        if values["type"] == "savings":
            if rule["type"] != "savings":
                raise validation.AppError(400, "Choose a fixed amount or percentage.")
            values["type"] = "fixed"
        if req.settings.legacy_demo and rule["destination"] and isinstance(values["name"], str) and not values["name"].strip():
            values["name"] = rule["destination"]
        active = rule_is_active(req, rule["beneficiaryId"], default=bool(rule["active"]))
        if active and not req.settings.legacy_demo and not (rule["walletId"] or rule["beneficiaryId"]):
            raise validation.AppError(400, "Create a rule for a saved destination to activate it.")
        # An older rule can be paused even if its priority predates the 1–10 range.
        legacy_values = req.settings.legacy_demo or (not active and "priority" not in req.data)
        fields = validation.rule_fields(values, legacy=legacy_values)
        result = split_rule.update(req.db, req.uid, req.resource_id, *fields, active=active)
        audit.record(req.db, req.uid, "rule_updated", req.resource_id)
        if active != bool(rule["active"]):
            audit.record(req.db, req.uid, "rule_activated" if active else "rule_paused", req.resource_id)
    return 200, result


def rule_is_active(req, beneficiary_id, *, default):
    active = validation.boolean_field(req.data, "active", "activate this rule", default)
    if active and not req.settings.legacy_demo:
        account = split_engine.require_salary_account(req.db, req.settings, req.uid)
        if req.data.get("confirmActivation") is not True:
            raise validation.AppError(400, "Review the split rule and explicitly confirm activation.")
        if (account["integration"] or account["provider"]) in {"paystack", "hepaid"} and beneficiary_id and not beneficiary.find(req.db, req.uid, beneficiary_id)["payoutLinked"]:
            raise validation.AppError(403, "Confirm the Beneficiary's bank account before activating this rule.")
    return active


def remove_rule(req):
    with write_transaction(req.db):
        removed = split_rule.remove(req.db, req.uid, req.resource_id)
        if removed:
            audit.record(req.db, req.uid, "rule_removed", req.resource_id)
        return 200, {"ok": removed}


def run_split(req):
    return 201, split_engine.run(req.db, req.settings, req.uid, *validation.split_fields(req.data))


def simulate_payin(req):
    require_legacy_funding(req)
    result = payment_service.simulate(req, *validation.payin_fields(req.data))
    return (200 if result["duplicate"] else 201), result


def begin_checkout(req):
    if req.settings.payment_provider != "hepaid":
        require_legacy_funding(req)
    amount = validation.minor_units(req.data.get("amount"), "pay-in amount", 100_000_000)
    auto_split = req.data.get("autoSplit", False)
    if not isinstance(auto_split, bool):
        raise validation.AppError(400, "Choose whether to split this salary automatically.")
    return 201, payment_service.begin_checkout(req, amount, auto_split)


def require_legacy_funding(req):
    if not req.settings.legacy_demo or salary_accounts.account_for(req.db, req.uid):
        raise validation.AppError(403, "Salary is credited through your dedicated collection account.")


def confirm_checkout(req):
    reference = validation.text_field(req.data, "reference", "checkout reference", 120)
    result = payment_service.confirm_checkout(req, reference)
    return (200 if result["duplicate"] else 201), result


def list_transactions(req):
    return 200, transaction.history(req.db, req.uid, req.data)


def transaction_detail(req):
    entry = transaction.find(req.db, req.uid, req.resource_id)
    if not entry:
        raise validation.AppError(404, "Transaction not found.")
    return 200, entry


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
    ("POST", "/api/confirm-email"): auth.confirm_email,
    ("POST", "/api/logout"): auth.logout,
    ("DELETE", "/api/account"): auth.delete_account,
    ("GET", "/api/account/export"): export_account,
    ("GET", "/api/me"): profile,
    ("PATCH", "/api/profile"): update_profile,
    ("POST", "/api/salary/account"): open_salary_account,
    ("POST", "/api/salary/sync"): sync_salary,
    ("POST", "/api/salary/run"): run_now,
    ("POST", "/api/salary/review"): review_split,
    ("GET", "/api/splits"): split_history,
    ("GET", "/api/wallets"): balances,
    ("POST", "/api/wallets/savings"): create_savings_wallet,
    ("POST", "/api/wallets"): save_wallet,
    ("GET", "/api/wallets/{id}"): wallet_detail,
    ("PATCH", "/api/wallets/{id}"): save_wallet,
    ("POST", "/api/wallets/return"): return_funds,
    ("GET", "/api/beneficiaries"): list_beneficiaries,
    ("POST", "/api/beneficiaries"): beneficiary_service.save,
    ("POST", "/api/beneficiaries/resolve"): resolve_beneficiary,
    ("POST", "/api/beneficiaries/link"): link_beneficiary,
    ("GET", "/api/beneficiaries/{id}"): beneficiary_detail,
    ("PATCH", "/api/beneficiaries/{id}"): beneficiary_service.save,
    ("DELETE", "/api/beneficiaries/{id}"): delete_beneficiary,
    ("GET", "/api/banks"): list_banks,
    ("POST", "/api/payouts/refresh"): refresh_payouts,
    ("GET", "/api/kyc"): kyc_status,
    ("POST", "/api/kyc/start"): start_kyc,
    ("POST", "/api/kyc/refresh"): refresh_kyc,
    ("POST", "/api/kyc/demo-verify"): verify_demo,
    ("GET", "/api/rules"): list_rules,
    ("POST", "/api/rules"): add_rule,
    ("GET", "/api/rules/{id}"): rule_detail,
    ("PATCH", "/api/rules/{id}"): update_rule,
    ("DELETE", "/api/rules/{id}"): remove_rule,
    ("POST", "/api/split"): run_split,
    ("POST", "/api/pay-in"): simulate_payin,
    ("POST", "/api/payments/checkout"): begin_checkout,
    ("POST", "/api/payments/confirm"): confirm_checkout,
    ("GET", "/api/transactions"): list_transactions,
    ("GET", "/api/transactions/{id}"): transaction_detail,
    ("GET", "/api/statements/pdf"): documents.statement,
    ("GET", "/api/statements/csv"): documents.statement_csv,
    ("GET", "/api/transaction-receipts/{id}"): documents.receipt,
    ("GET", "/api/receipts/{id}"): receipt,
    ("POST", "/api/receipts/email"): email_receipt,
    ("GET", "/api/notifications"): list_notifications,
    ("POST", "/api/notifications/read"): read_notifications,
    ("POST", "/api/admin/login"): admin.login,
    ("POST", "/api/admin/password-reset"): admin.password_reset,
    ("POST", "/api/admin/password-reset/confirm"): admin.confirm_password_reset,
    ("GET", "/api/admin/profile"): admin.profile,
    ("PATCH", "/api/admin/profile"): admin.update_profile,
    ("GET", "/api/admin/users"): admin.list_users,
    ("GET", "/api/admin/overview"): admin.overview,
    ("GET", "/api/admin/users/{id}"): admin.detail,
    ("POST", "/api/admin/salary-payins"): admin.test_payin,
    ("GET", "/api/admin/salary-payins"): admin.salary_history,
    ("GET", "/api/admin/salary-payins/{id}"): admin.salary_payment,
}
