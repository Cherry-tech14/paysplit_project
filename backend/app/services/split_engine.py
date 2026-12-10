from ..database import transaction
from ..models import split_rule, wallet
from ..validation import AppError, major_units, minor_units
from . import kyc_service, ledger_service


def allocate(income_minor, rules):
    active = [rule for rule in rules if rule["active"]]
    if not active:
        raise AppError(400, "Add at least one active split rule.")
    allocations = []
    for rule in active:
        value = minor_units(rule["value"], "rule value")
        # Percentage values are in hundredths of a percent. Round each transfer half up.
        amount = (income_minor * value + 5_000) // 10_000 if rule["type"] == "percent" else value
        allocations.append((rule, amount))
    if sum(amount for _, amount in allocations) > income_minor:
        raise AppError(400, "Your rules exceed this pay cycle's income.")
    return allocations


def run(db, settings, uid, income_minor, cycle):
    if settings.kyc_mode == "didit":
        # Fetch the current provider decision before taking the ledger's write lock.
        kyc_service.refresh(db, uid, settings)
    with transaction(db):
        if not kyc_service.verified(db, uid, settings):
            raise AppError(403, "Complete ID verification and the liveness check before running a split.")
        existing = db.execute(
            "SELECT id FROM transactions WHERE user_id = ? AND type = 'split' AND split_cycle = ?", (uid, cycle)
        ).fetchone()
        if existing:
            raise AppError(409, "A split already exists for this pay cycle.")
        balance = wallet.balance_minor(db, uid)
        if balance < income_minor:
            raise AppError(400, "Your collection balance must cover the salary amount.")
        allocations = allocate(income_minor, split_rule.list_for_user(db, uid))
        total = sum(amount for _, amount in allocations)
        split_id = ledger_service.record_split(db, uid, cycle, allocations)
        return {"splitId": split_id, "distributed": major_units(total),
                "remaining": major_units(income_minor - total), "balance": major_units(balance - total)}
