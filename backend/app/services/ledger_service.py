from dataclasses import dataclass

from ..models import audit, beneficiary, ledger, wallet
from ..validation import AppError, major_units, timestamp
from . import notification_service, payout_service


@dataclass(frozen=True)
class Allocation:
    rule: dict
    amount_minor: int
    status: str = "completed"
    requested_minor: int | None = None
    outcome: str | None = None
    wallet_account: str | None = None
    available_minor: int | None = None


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


def record_split(db, uid, cycle, allocations, payouts, source, *, income_minor=None):
    """Called inside the split engine's balance-checking write transaction."""
    total = sum(entry.amount_minor for entry in allocations)
    created = timestamp()
    description = "Automatic salary split" if source == "scheduled" else "Manual salary split"
    status = payout_service.split_status({entry.status for entry in allocations})
    split_id = ledger.append(db, uid, "split", -total, description, created, cycle=cycle,
                             status=status, requested_minor=income_minor)
    for entry in allocations:
        rule = entry.rule
        recipient = payouts.get(rule["id"])
        entry_id = ledger.append(
            db, uid, "transfer", -entry.amount_minor, rule["name"], created, destination=rule["destination"],
            split_id=split_id, rule_type=rule["type"], status=entry.status, wallet_account=entry.wallet_account,
            requested_minor=entry.requested_minor, outcome=entry.outcome,
            rule_id=rule["id"], wallet_id=rule["walletId"], beneficiary_id=rule["beneficiaryId"], priority=rule["priority"],
            category=rule["category"], available_minor=entry.available_minor,
        )
        if recipient:
            route = beneficiary.payout_route(db, uid, rule["beneficiaryId"], "hepaid" if recipient == "HEPAID" else "paystack")
            provider = "hepaid" if recipient == "HEPAID" else "paystack"
            payout_service.enqueue(db, entry_id, recipient, entry.amount_minor, narration=rule["narration"],
                                   bank_code=route["bankCode"] if route else None,
                                   account_number=route["accountNumber"] if route else None,
                                   account_name=route["accountName"] if route else None, provider=provider)
    audit.record(db, uid, "split_" + source, split_id)
    if status != "pending":
        notification_service.split_finished(db, split_id, status)
    return split_id
