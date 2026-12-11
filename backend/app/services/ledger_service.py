from ..models import audit, ledger, wallet
from ..validation import AppError, major_units, timestamp
from . import notification_service, payout_service


def credit(db, uid, amount_minor, reference):
    """Record or reuse a pay-in inside the caller's write transaction."""
    existing = db.execute(
        """SELECT amount_minor FROM transactions
           WHERE user_id = ? AND type = 'payin' AND reference = ?""", (uid, reference)
    ).fetchone()
    if existing and existing[0] != amount_minor:
        raise AppError(409, "That payment reference already has a different amount.")
    if not existing:
        ledger.append(db, uid, "payin", amount_minor, "Salary pay-in", timestamp(), reference=reference)
    return {"balance": major_units(wallet.balance_minor(db, uid)), "duplicate": bool(existing)}


def record_split(db, uid, cycle, allocations, payouts, source):
    """Called inside the split engine's balance-checking write transaction."""
    total = sum(amount for _, amount in allocations)
    created = timestamp()
    description = "Automatic salary split" if source == "scheduled" else "Manual salary split"
    split_id = ledger.append(db, uid, "split", -total, description, created, cycle=cycle,
                             status="pending" if payouts else "completed")
    for rule, amount in allocations:
        recipient = payouts.get(rule["id"])
        entry_id = ledger.append(db, uid, "transfer", -amount, rule["name"], created, destination=rule["destination"],
                                 split_id=split_id, rule_type=rule["type"], status="pending" if recipient else "completed")
        if recipient:
            payout_service.enqueue(db, entry_id, recipient, amount)
    audit.record(db, uid, "split_" + source, split_id)
    if not payouts:
        notification_service.split_finished(db, split_id, "completed")
    return split_id
