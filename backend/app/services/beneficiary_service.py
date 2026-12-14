from .. import validation
from ..database import transaction
from ..integrations import gateway
from ..models import audit, beneficiary, split_rule, transaction as entries


def resolve(req):
    account = validation.account_number(req.data)
    bank = validation.bank_code(req.data)
    return {"accountName": gateway.for_payout(req.settings).resolve_account(req.settings, account, bank)}


def details(req):
    uid, beneficiary_id = req.uid, req.resource_id
    row = beneficiary.find(req.db, uid, beneficiary_id)
    if not row:
        raise validation.AppError(404, "Beneficiary not found.")
    rule = split_rule.for_destination(req.db, uid, None, beneficiary_id)
    return {**row, "payoutLinked": bool(row["payoutLinked"]),
            "rule": split_rule.find(req.db, uid, rule["id"]) if rule else None,
            "activity": entries.history(req.db, uid, {"beneficiaryId": beneficiary_id}, limit=5)}


def payment_details(req, name):
    data = req.data
    account = validation.account_number(data)
    adapter = gateway.for_payout(req.settings) if req.settings.payout_provider != "demo" else None
    if not adapter and "bankCode" not in data:
        bank = validation.text_field(data, "bank", "bank name", 80)
        return bank, account, None, None, None, None
    if req.settings.legacy_demo and "bankCode" not in data:
        bank = validation.text_field(data, "bank", "bank name", 80)
        return bank, account, None, None, None, None
    code = validation.bank_code(data)
    owner = None
    if not req.settings.legacy_demo or req.settings.payout_provider == "hepaid":
        confirmed = validation.text_field(data, "accountNameConfirmed", "confirmed bank account name", 120)
        owner = adapter.resolve_account(req.settings, account, code)
        if confirmed != owner:
            raise validation.AppError(409, "Look up this account again and confirm the returned account name.")
    recipient, bank = adapter.create_recipient(req.settings, owner or name, account, code)
    return bank, account, recipient, owner, code, account if recipient == "HEPAID" else None


def save(req):
    name = validation.text_field(req.data, "name", "beneficiary name", 80)
    category = validation.text_field(req.data, "category", "beneficiary category", 40, "Other" if req.settings.legacy_demo else "")
    narration = validation.optional_text(req.data, "narration", "payment narration", 100)
    beneficiary_id = req.resource_id
    if not beneficiary_id:
        bank, account, recipient, owner, code, payout_account = payment_details(req, name)
        with transaction(req.db):
            item = beneficiary.create(req.db, req.uid, name, bank, account, category=category,
                                      recipient_code=recipient, account_name=owner, bank_code=code,
                                      narration=narration, payout_account_number=payout_account)
            audit.record(req.db, req.uid, "beneficiary_created", item["id"])
        return 201, item

    previous = beneficiary.find(req.db, req.uid, beneficiary_id)
    if previous is None:
        raise validation.AppError(404, "Beneficiary not found.")
    details_changed = any(key in req.data for key in ("account", "bank", "bankCode", "accountNameConfirmed"))
    replacement = None
    if details_changed:
        if req.data.get("confirmAccountChange") is not True:
            raise validation.AppError(400, "Review and confirm the new bank details. Its existing rule will be paused.")
        if previous["payoutLinked"] and req.settings.payout_provider == "demo":
            raise validation.AppError(503, "Load the payment provider settings to edit a linked bank account.")
        replacement = payment_details(req, name)
    with transaction(req.db):
        current = beneficiary.find(req.db, req.uid, beneficiary_id)
        if current is None:
            raise validation.AppError(404, "Beneficiary not found.")
        if replacement and dict(current) != dict(previous):
            raise validation.AppError(409, "This Beneficiary changed while the bank checked the account. Review its current details.")
        beneficiary.update(req.db, req.uid, beneficiary_id, name, category, narration)
        if replacement:
            beneficiary.replace_payment_details(req.db, req.uid, beneficiary_id, *replacement)
        audit.record(req.db, req.uid, "beneficiary_payment_details_changed" if replacement else "beneficiary_updated", beneficiary_id)
        return 200, details(req)
