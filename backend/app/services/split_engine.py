import hashlib
import json
from dataclasses import asdict

from ..database import transaction
from ..models import beneficiary, split_rule, wallet
from ..models.transaction import split_id_for_cycle
from ..validation import AppError, major_units
from . import kyc_service, ledger_service, payout_service
from .ledger_service import Allocation


def planned_amounts(income_minor, rules, *, allow_over_budget=False):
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
    if not allow_over_budget and sum(amount for _, amount in allocations) * 10_000 + fractional_total > income_minor * 10_000:
        raise AppError(400, "Your rules exceed this pay cycle's income.")
    # Round the combined amount, then distribute the remaining kobo by largest remainder.
    # Stable sorting gives the earlier rule the extra kobo when two remainders tie.
    extra_kobo = (fractional_total + 5_000) // 10_000
    largest = sorted(range(len(allocations)), key=remainders.__getitem__, reverse=True)
    for index in largest[:extra_kobo]:
        rule, amount = allocations[index]
        allocations[index] = rule, amount + 1
    return allocations


def require_verification(db, settings, uid):
    if not kyc_service.verified(db, uid, settings):
        raise AppError(403, "Complete ID verification and the liveness check before moving salary funds.")


def require_salary_account(db, settings, uid):
    require_verification(db, settings, uid)
    account = db.execute(
        """SELECT a.* FROM salary_accounts a JOIN users u ON u.id = a.user_id
           WHERE a.user_id = ? AND u.closed_at IS NULL AND u.email_verified = 1 AND u.role = 'member'""", (uid,),
    ).fetchone()
    if (not account or not account["account_number"]
            or (account["integration"] or account["provider"]) != settings.salary_provider):
        raise AppError(403, "Activate your salary account before using this financial feature.")
    return account


def run(db, settings, uid, income_minor, cycle, *, source="manual"):
    if settings.kyc_mode == "didit":
        # Fetch the current provider decision before taking the ledger's write lock.
        kyc_service.refresh(db, uid, settings)
    with transaction(db):
        if db.execute("SELECT 1 FROM salary_accounts WHERE user_id = ?", (uid,)).fetchone() or (
            source == "manual" and not settings.legacy_demo
        ):
            raise AppError(403, "Run Now applies to a confirmed salary payment.")
        require_verification(db, settings, uid)
        if split_id_for_cycle(db, uid, cycle):
            raise AppError(409, "A split already exists for this pay cycle.")
        balance = wallet.balance_minor(db, uid)
        if balance < income_minor:
            raise AppError(400, "Your collection balance must cover the salary amount.", "insufficient_funds")
        allocations = planned_amounts(income_minor, split_rule.list_for_user(db, uid))
        total = sum(amount for _, amount in allocations)
        routes = beneficiary.payout_routes(db, uid, settings.payout_provider)
        payouts = {rule["id"]: routes[rule["beneficiaryId"]]["recipientCode"] for rule, amount in allocations
                   if amount > 0 and rule["type"] != "savings" and rule["beneficiaryId"] in routes}
        accounts = wallet.accounts(db, uid)
        entries = [Allocation(rule, amount, "pending" if rule["id"] in payouts else "completed",
                              wallet_account=accounts.get(rule["walletId"])) for rule, amount in allocations]
        split_id = ledger_service.record_split(db, uid, cycle, entries, payouts, source, income_minor=income_minor)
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


def plan_salary(db, uid, income_minor, rules, provider):
    accounts = wallet.accounts(db, uid)
    routes = beneficiary.payout_routes(db, uid, provider)
    remaining = min(income_minor, wallet.balance_minor(db, uid))
    entries = []
    payouts = {}
    for rule, requested in planned_amounts(income_minor, rules, allow_over_budget=True):
        account = accounts.get(rule["walletId"])
        beneficiary_id = rule["beneficiaryId"]
        route = routes.get(beneficiary_id)
        reason = None
        if not account and not beneficiary_id:
            reason = "Choose a destination for this rule."
        elif not account and provider == "paystack" and not route:
            reason = "The beneficiary needs a linked Paystack test recipient."
        elif not account and provider == "hepaid" and not route:
            reason = "The beneficiary needs a verified bank account for HePaid payouts."
        elif requested > remaining:
            reason = "Insufficient salary remaining at this priority."
        elif requested == 0:
            reason = "The calculated amount rounds to zero kobo."
        if reason:
            entries.append(Allocation(rule, 0, "skipped", requested, reason, account, remaining))
            continue
        status = "completed" if account else "pending" if route else "simulated"
        entries.append(Allocation(rule, requested, status, requested, wallet_account=account, available_minor=remaining))
        if route:
            payouts[rule["id"]] = route["recipientCode"]
        remaining -= requested
    return entries, payouts


def confirmed_payment(db, uid, payment_id):
    payment = db.execute(
        """SELECT p.*, t.amount_minor FROM salary_payins p JOIN transactions t ON t.id = p.transaction_id
           WHERE p.user_id = ? AND p.transaction_id = ?""", (uid, payment_id),
    ).fetchone()
    if payment is None:
        raise AppError(404, "Confirmed salary payment not found.")
    return payment


def payment_plan(db, settings, uid, payment):
    if not payment["eligible"] or split_id_for_cycle(db, uid, payment["cycle"]):
        raise AppError(409, "A salary payment already covers this month's split.", "cycle_closed")
    if (payment["integration"] or payment["provider"]) != settings.salary_provider:
        raise AppError(503, "Load the salary account provider settings before running this split.")
    require_salary_account(db, settings, uid)
    return plan_salary(db, uid, payment["amount_minor"], split_rule.list_for_user(db, uid),
                       payment["integration"] or payment["provider"])


def review_digest(payment_id, entries, payouts):
    snapshot = json.dumps([payment_id, [asdict(entry) for entry in entries], payouts], sort_keys=True)
    return hashlib.sha256(snapshot.encode()).hexdigest()


def review_confirmed(db, settings, uid, payment_id):
    payment = confirmed_payment(db, uid, payment_id)
    if payment["split_id"]:
        return {"splitId": payment["split_id"], "paymentId": payment_id}
    entries, payouts = payment_plan(db, settings, uid, payment)
    return {
        "paymentId": payment_id, "cycle": payment["cycle"], "salaryAmount": major_units(payment["amount_minor"]),
        "review": review_digest(payment_id, entries, payouts),
        "remaining": major_units(min(payment["amount_minor"], wallet.balance_minor(db, uid)) -
                                 sum(entry.amount_minor for entry in entries)),
        "allocations": [
            {"name": entry.rule["name"], "destination": entry.rule["destination"], "priority": entry.rule["priority"],
             "requested": major_units(entry.requested_minor), "available": major_units(entry.available_minor),
             "amount": major_units(entry.amount_minor), "status": entry.status, "reason": entry.outcome}
            for entry in entries
        ],
    }


def run_confirmed(db, settings, uid, payment_id, *, source, review=None):
    if settings.kyc_mode == "didit":
        payment = confirmed_payment(db, uid, payment_id)
        if payment["split_id"]:
            return payment["split_id"]
        kyc_service.refresh(db, uid, settings)
    with transaction(db):
        payment = confirmed_payment(db, uid, payment_id)
        if payment["split_id"]:
            return payment["split_id"]
        entries, payouts = payment_plan(db, settings, uid, payment)
        if source == "manual" and review != review_digest(payment_id, entries, payouts):
            raise AppError(409, "Review the current allocations before confirming Run Now.", "review_required")
        split_id = ledger_service.record_split(db, uid, payment["cycle"], entries, payouts, source,
                                              income_minor=payment["amount_minor"])
        db.execute("UPDATE salary_payins SET split_id = ?, last_error = NULL WHERE transaction_id = ?", (split_id, payment_id))
        return split_id
