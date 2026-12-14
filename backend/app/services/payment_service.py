from ..database import transaction
from ..integrations import gateway
from ..models import wallet
from ..security import new_id
from ..validation import AppError, major_units, timestamp
from . import salary_splits
from .ledger_service import credit


def simulate(req, amount_minor, reference):
    if req.settings.payment_provider != "demo":
        raise AppError(403, "Use the configured payment checkout to fund this wallet.")
    with transaction(req.db):
        return credit(req.db, req.uid, amount_minor, reference)


def begin_checkout(req, amount_minor, auto_split=False):
    reference = "PS-" + new_id()
    cycle = timestamp()[:7] if auto_split else None
    provider = req.settings.payment_provider
    url = gateway.for_checkout(req.settings).checkout(req.settings, req.user["email"], amount_minor, reference)
    req.db.execute(
        """INSERT INTO checkout_intents(reference, user_id, amount_minor, salary_cycle, provider)
           VALUES (?, ?, ?, ?, ?)""", (reference, req.uid, amount_minor, cycle, provider),
    )
    return {"reference": reference, "url": url}


def confirm_checkout(req, reference):
    row = req.db.execute(
        "SELECT amount_minor, salary_cycle, provider FROM checkout_intents WHERE reference = ? AND user_id = ?",
                         (reference, req.uid)).fetchone()
    if not row:
        raise AppError(404, "Checkout not found for this account.")
    result, job = settle_checkout(req.db, req.settings, req.uid, req.user["email"], reference, row)
    if result is None:
        raise AppError(404, "Checkout not found for this account.")
    if job:
        result["salarySplit"] = salary_splits.run_job(req.db, req.settings, job)
        result["balance"] = major_units(wallet.balance_minor(req.db, req.uid))
    return result


def settle_checkout(db, settings, uid, email, reference, row):
    amount, cycle = row["amount_minor"], row["salary_cycle"]
    provider = row["provider"] if "provider" in row.keys() else ""
    gateway.for_provider(settings, provider or settings.payment_provider).verify(settings, reference, email, amount)
    with transaction(db):
        if not db.execute("SELECT 1 FROM checkout_intents WHERE reference = ? AND user_id = ?",
                          (reference, uid)).fetchone():
            return None, None
        result = credit(db, uid, amount, reference)
        job = salary_splits.enqueue(db, uid, cycle, reference, amount) if cycle else None
        return result, job


def receive_checkout(db, settings, reference):
    row = db.execute(
        """SELECT c.amount_minor, c.salary_cycle, c.provider, c.user_id, u.email FROM checkout_intents c
           JOIN users u ON u.id = c.user_id WHERE c.reference = ?""", (reference,)
    ).fetchone()
    if row:
        settle_checkout(db, settings, row["user_id"], row["email"], reference, row)
