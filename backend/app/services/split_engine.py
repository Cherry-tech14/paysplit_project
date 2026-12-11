from ..database import transaction
from ..models import beneficiary, split_rule, wallet
from ..models.transaction import split_id_for_cycle
from ..validation import AppError, major_units
from . import kyc_service, ledger_service, payout_service


def allocate(income_minor, rules):
    active = [rule for rule in rules if rule["active"]]
    if not active:
        raise AppError(400, "Add at least one active split rule.")
    allocations = []
    remainders = []
    for rule in active:
        value = rule["valueMinor"]
        amount, remainder = divmod(income_minor * value, 10_000) if rule["type"] == "percent" else (value, 0)
        allocations.append((rule, amount))
        remainders.append(remainder)
    fractional_total = sum(remainders)
    if sum(amount for _, amount in allocations) * 10_000 + fractional_total > income_minor * 10_000:
        raise AppError(400, "Your rules exceed this pay cycle's income.")
    # Round the combined amount, then distribute the remaining kobo by largest remainder.
    # Stable sorting gives the earlier rule the extra kobo when two remainders tie.
    extra_kobo = (fractional_total + 5_000) // 10_000
    largest = sorted(range(len(allocations)), key=remainders.__getitem__, reverse=True)
    for index in largest[:extra_kobo]:
        rule, amount = allocations[index]
        allocations[index] = rule, amount + 1
    return allocations


def run(db, settings, uid, income_minor, cycle, *, source="manual"):
    if settings.kyc_mode == "didit":
        # Fetch the current provider decision before taking the ledger's write lock.
        kyc_service.refresh(db, uid, settings)
    with transaction(db):
        if not kyc_service.verified(db, uid, settings):
            raise AppError(403, "Complete ID verification and the liveness check before running a split.")
        if split_id_for_cycle(db, uid, cycle):
            raise AppError(409, "A split already exists for this pay cycle.")
        balance = wallet.balance_minor(db, uid)
        if balance < income_minor:
            raise AppError(400, "Your collection balance must cover the salary amount.", "insufficient_funds")
        allocations = allocate(income_minor, split_rule.list_for_user(db, uid))
        total = sum(amount for _, amount in allocations)
        recipients = beneficiary.payout_codes(db, uid)
        payouts = {rule["id"]: recipients[rule["beneficiaryId"]] for rule, amount in allocations
                   if amount > 0 and rule["type"] != "savings" and rule["beneficiaryId"] in recipients}
        split_id = ledger_service.record_split(db, uid, cycle, allocations, payouts, source)
        balance -= total
    status = "completed"
    if payouts:
        payout_service.process_pending(db, settings, split_id=split_id)
        with transaction(db, write=False):
            split = db.execute("SELECT status FROM transactions WHERE id = ?", (split_id,)).fetchone()
            if split is None:
                raise AppError(401, "Sign in to continue.")
            status = split["status"]
            refunded = db.execute(
                "SELECT COALESCE(SUM(amount_minor), 0) FROM transactions "
                "WHERE split_id = ? AND type = 'refund'", (split_id,)
            ).fetchone()[0]
            total -= refunded
            balance = wallet.balance_minor(db, uid)
    return {"splitId": split_id, "distributed": major_units(total), "remaining": major_units(income_minor - total),
            "balance": major_units(balance), "status": status}
