from ..database import transaction
from ..integrations import paystack
from ..models import wallet
from ..security import new_id
from ..validation import AppError, major_units, timestamp
from . import salary_splits
from .ledger_service import credit


def simulate(req, amount_minor, reference):
    if req.settings.paystack_key:
        raise AppError(403, "Use Paystack test checkout to fund this wallet.")
    with transaction(req.db):
        return credit(req.db, req.uid, amount_minor, reference)


def begin_checkout(req, amount_minor, auto_split=False):
    reference = "PS-" + new_id()
    cycle = timestamp()[:7] if auto_split else None
    url = paystack.checkout(req.settings, req.user["email"], amount_minor, reference)
    req.db.execute("INSERT INTO checkout_intents(reference, user_id, amount_minor, salary_cycle) VALUES (?, ?, ?, ?)",
                   (reference, req.uid, amount_minor, cycle))
    return {"reference": reference, "url": url}


def confirm_checkout(req, reference):
    row = req.db.execute("SELECT amount_minor, salary_cycle FROM checkout_intents WHERE reference = ? AND user_id = ?",
                         (reference, req.uid)).fetchone()
    if not row:
        raise AppError(404, "Checkout not found for this account.")
    amount, cycle = row["amount_minor"], row["salary_cycle"]
    paystack.verify(req.settings, reference, req.user["email"], amount)
    with transaction(req.db):
        result = credit(req.db, req.uid, amount, reference)
        if not cycle:
            return result
        job = salary_splits.enqueue(req.db, req.uid, cycle, reference, amount)
    result["salarySplit"] = salary_splits.run_job(req.db, req.settings, job)
    result["balance"] = major_units(wallet.balance_minor(req.db, req.uid))
    return result
