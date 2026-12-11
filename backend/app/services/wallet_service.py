from ..database import transaction
from ..models import audit, ledger, wallet
from ..validation import AppError, major_units, minor_units, text_field, timestamp
from . import kyc_service, salary_accounts, split_engine


def return_funds(req):
    amount = minor_units(req.data.get("amount"), "amount to return")
    wallet_id = text_field(req.data, "walletId", "wallet")
    reference = text_field(req.data, "reference", "transfer reference", 120)
    if req.settings.kyc_mode == "didit":
        kyc_service.refresh(req.db, req.uid, req.settings)
    with transaction(req.db):
        current = wallet.find(req.db, req.uid, wallet_id)
        if current is None:
            raise AppError(404, "Wallet not found.")
        account = current["ledger_account"]
        existing = req.db.execute(
            """SELECT id, amount_minor, debit_account FROM transactions
               WHERE user_id = ? AND reference = ? AND type = 'wallet_return'""", (req.uid, reference),
        ).fetchone()
        if existing:
            if (existing["amount_minor"], existing["debit_account"]) != (amount, account):
                raise AppError(409, "This transfer reference already belongs to a different Wallet return.")
            entry_id = existing["id"]
        else:
            salary = split_engine.require_salary_account(req.db, req.settings, req.uid)
            if not salary_accounts.supports_wallet_return(salary):
                raise AppError(403, "Wallet returns are unavailable with this salary account provider.")
            if not req.settings.legacy_demo and req.data.get("confirmed") is not True:
                raise AppError(400, "Confirm the Wallet, salary account and amount before moving funds.")
            if wallet.balance_minor(req.db, req.uid, account) < amount:
                raise AppError(400, "This Wallet has insufficient funds.", "insufficient_funds")
            entry_id = ledger.append(req.db, req.uid, "wallet_return", amount, "Wallet return", timestamp(),
                                     reference=reference, destination=current["name"], wallet_account=account,
                                     wallet_id=wallet_id, category=current["category"], fee_minor=0)
            audit.record(req.db, req.uid, "wallet_return", entry_id)
        return {"transactionId": entry_id, "duplicate": bool(existing),
                "wallet": wallet.details(req.db, current), "salaryBalance": major_units(wallet.balance_minor(req.db, req.uid))}
