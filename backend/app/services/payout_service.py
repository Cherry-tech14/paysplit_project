from datetime import datetime, timedelta, timezone

from ..database import transaction
from ..integrations import gateway
from ..models import audit, ledger
from ..validation import AppError, timestamp
from . import kyc_service, notification_service


OPEN = {"pending", "retrying", "approval_required"}
SOURCE = """
    SELECT p.*, t.user_id, t.split_id, t.status FROM payouts AS p
    JOIN transactions AS t ON t.id = p.transaction_id
"""


def provider_for(payout, settings):
    return payout["provider"] or ("hepaid" if payout["account_number"] else settings.payout_provider)


def enqueue(db, transaction_id, recipient_code, amount_minor, *, narration="", bank_code=None,
            account_number=None, account_name=None, provider=None):
    db.execute(
        """INSERT INTO payouts(transaction_id, reference, recipient_code, amount_minor, narration,
           bank_code, account_number, account_name, provider) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (transaction_id, "ps-payout-" + transaction_id, recipient_code, amount_minor, narration,
         bank_code, account_number, account_name, provider),
    )


def split_status(states):
    if states & OPEN:
        return "pending"
    if states & {"failed", "reversed", "skipped"}:
        return "partial" if states & {"completed", "simulated"} else "failed"
    return "completed"


def update_split_status(db, split_id):
    status = split_status({row[0] for row in db.execute(
        "SELECT status FROM transactions WHERE split_id = ? AND type = 'transfer'", (split_id,)
    )})
    changed = db.execute("UPDATE transactions SET status = ? WHERE id = ? AND status <> ?",
                         (status, split_id, status)).rowcount
    if changed and status != "pending":
        notification_service.split_finished(db, split_id, status)


def record_status(db, payout, status, message=None, *, submitted=False):
    with transaction(db):
        entry = db.execute("""SELECT status, destination, description, beneficiary_id, rule_id, rule_priority,
                              destination_category FROM transactions WHERE id = ?""",
                           (payout["transaction_id"],)).fetchone()
        if entry is None:
            return None
        current = entry["status"]
        if current in {"failed", "reversed"} or (current == "completed" and status != "reversed"):
            return current
        db.execute(
            "UPDATE payouts SET submitted = MAX(submitted, ?), last_error = ? WHERE transaction_id = ?",
            (submitted, message, payout["transaction_id"]),
        )
        db.execute("UPDATE transactions SET status = ? WHERE id = ?", (status, payout["transaction_id"]))
        destination = entry["destination"] or entry["description"]
        if status in {"failed", "reversed"}:
            ledger.append(db, payout["user_id"], "refund", payout["amount_minor"], "Payout returned to collection",
                          timestamp(), reference=payout["reference"], split_id=payout["split_id"],
                          beneficiary_id=entry["beneficiary_id"], rule_id=entry["rule_id"], priority=entry["rule_priority"],
                          category=entry["destination_category"])
            notification_service.payout_returned(db, payout, destination, status)
        elif status == "retrying" and current != status:
            notification_service.payout_delayed(db, payout, destination)
        if status in {"completed", "failed", "reversed"} and current != status:
            audit.record(db, payout["user_id"], "transfer_" + status, payout["transaction_id"])
            if status == "completed":
                notification_service.disbursement_receipt(db, payout)
        elif status in OPEN:
            audit.record(db, payout["user_id"], "payout_" + status, payout["transaction_id"])
        update_split_status(db, payout["split_id"])
        return status


def apply_provider_status(db, payout, status):
    if status == "otp":
        return record_status(db, payout, "approval_required", "Paystack is waiting for transfer approval.", submitted=True)
    state = {"success": "completed", "succeeded": "completed", "failed": "failed",
             "reversed": "reversed"}.get(status, "pending")
    return record_status(db, payout, state, submitted=True)


def process(db, settings, payout):
    transaction_id = payout["transaction_id"]
    now = datetime.now(timezone.utc)
    lease = (now + timedelta(seconds=60)).isoformat()
    claimed = db.execute(
        """UPDATE payouts SET lease_until = ? WHERE transaction_id = ?
           AND (lease_until IS NULL OR lease_until < ?)""",
        (lease, transaction_id, now.isoformat()),
    ).rowcount
    if not claimed:
        return payout["status"]
    try:
        payout = db.execute(SOURCE + " WHERE p.transaction_id = ?", (transaction_id,)).fetchone()
        if payout is None:
            return None
        if payout["status"] in {"failed", "reversed"}:
            return payout["status"]
        audit.record(db, payout["user_id"], "payout_reconciliation_attempt", transaction_id)
        adapter = gateway.for_provider(settings, provider_for(payout, settings))
        status = adapter.verify_transfer(settings, payout)
        if status is not None:
            return apply_provider_status(db, payout, status)
        if payout["submitted"] or payout["status"] == "completed":
            return record_status(db, payout, "pending", "Awaiting Paystack confirmation.")

        if settings.kyc_mode == "didit":
            kyc_service.refresh(db, payout["user_id"], settings)
        if not kyc_service.verified(db, payout["user_id"], settings):
            return record_status(db, payout, "retrying", "Complete ID verification and liveness before sending this payout.")

        # Record the attempt before contacting Paystack. Later retries reuse this reference.
        ready = db.execute(
            """UPDATE payouts SET attempted = 1 WHERE transaction_id = ? AND submitted = 0
               AND lease_until = ? AND lease_until > ?""",
            (transaction_id, lease, timestamp()),
        ).rowcount
        if not ready:
            return payout["status"]
        audit.record(db, payout["user_id"], "payout_submission_attempt", transaction_id)
        try:
            status = adapter.initiate_transfer(settings, payout)
        except AppError as error:
            # Only a definitive first-attempt rejection proves that no earlier request could have paid out.
            if error.code == "payout_recipient_rejected" and not payout["attempted"]:
                return record_status(db, payout, "failed", str(error))
            raise
        if status == "otp":
            return apply_provider_status(db, payout, status)
        record_status(db, payout, "pending", submitted=True)
        status = adapter.verify_transfer(settings, payout)
        return apply_provider_status(db, payout, status) if status is not None else "pending"
    except AppError as error:
        return record_status(db, payout, "retrying", str(error))
    finally:
        db.execute(
            "UPDATE payouts SET lease_until = NULL WHERE transaction_id = ? AND lease_until = ?",
            (transaction_id, lease),
        )


def process_pending(db, settings, *, uid=None, split_id=None):
    states = ("pending", "retrying", "approval_required", "completed") if uid is not None else (
        "pending", "retrying", "approval_required"
    )
    query = SOURCE + " WHERE t.status IN (" + ", ".join("?" for _ in states) + ")"
    params = list(states)
    if uid is not None:
        query += " AND t.user_id = ?"
        params.append(uid)
    if split_id is not None:
        query += " AND t.split_id = ?"
        params.append(split_id)
    jobs = db.execute(query + " ORDER BY t.rowid", params).fetchall()
    summary = {"completed": 0, "pending": 0, "failed": 0}
    for payout in jobs:
        status = process(db, settings, payout)
        if status is None:
            continue
        key = "pending" if status in OPEN else "failed" if status in {"failed", "reversed"} else "completed"
        summary[key] += 1
    return summary


def receive(db, settings, reference):
    payout = db.execute(SOURCE + " WHERE p.reference = ?", (reference,)).fetchone()
    if payout:
        status = gateway.for_provider(settings, provider_for(payout, settings)).verify_transfer(settings, payout)
        if status is None:
            raise AppError(502, "Paystack transfer is awaiting confirmation.")
        apply_provider_status(db, payout, status)
