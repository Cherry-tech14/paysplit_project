from ..database import transaction
from ..models import ledger, wallet
from ..validation import AppError, major_units, timestamp


def credit(db, uid, amount_minor, reference):
    with transaction(db):
        existing = db.execute(
            """SELECT CAST(ROUND(amount * 100) AS INTEGER) FROM transactions
               WHERE user_id = ? AND type = 'payin' AND reference = ?""", (uid, reference)
        ).fetchone()
        if existing and existing[0] != amount_minor:
            raise AppError(409, "That payment reference already has a different amount.")
        if not existing:
            ledger.append(db, uid, "payin", amount_minor, "Salary pay-in", timestamp(), reference=reference)
        return {"balance": major_units(wallet.balance_minor(db, uid)), "duplicate": bool(existing)}


def record_split(db, uid, cycle, allocations):
    """Called inside the split engine's balance-checking write transaction."""
    total = sum(amount for _, amount in allocations)
    created = timestamp()
    split_id = ledger.append(db, uid, "split", -total, "Automatic salary split", created, cycle=cycle)
    for rule, amount in allocations:
        ledger.append(db, uid, "transfer", -amount, rule["name"], created, destination=rule["destination"],
                      split_id=split_id, rule_type=rule["type"])
    return split_id
