from ..integrations import paystack
from ..security import new_id
from ..validation import AppError
from .ledger_service import credit


def simulate(req, amount_minor, reference):
    if req.settings.paystack_key:
        raise AppError(403, "Use Paystack test checkout to fund this wallet.")
    return credit(req.db, req.uid, amount_minor, reference)


def begin_checkout(req, amount_minor):
    reference = "PS-" + new_id()
    url = paystack.checkout(req.settings, req.user["email"], amount_minor, reference)
    req.db.execute("INSERT INTO checkout_intents(reference, user_id, amount_minor) VALUES (?, ?, ?)",
                   (reference, req.uid, amount_minor))
    return {"reference": reference, "url": url}


def confirm_checkout(req, reference):
    row = req.db.execute("SELECT amount_minor FROM checkout_intents WHERE reference = ? AND user_id = ?",
                         (reference, req.uid)).fetchone()
    if not row:
        raise AppError(404, "Checkout not found for this account.")
    paystack.verify(req.settings, reference, req.user["email"], row["amount_minor"])
    return credit(req.db, req.uid, row["amount_minor"], reference)
