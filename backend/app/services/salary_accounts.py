import sqlite3
import time
from calendar import monthrange
from datetime import datetime, timedelta, timezone

from ..database import transaction
from ..integrations import gateway, hepaid, paystack
from ..models import audit, ledger
from ..models.transaction import split_id_for_cycle
from ..validation import AppError, major_units, timestamp
from . import kyc_service, notification_service, split_engine


NIGERIA_TIME = timezone(timedelta(hours=1))
PAYMENTS = """
    SELECT p.*, t.amount_minor, t.created_at, s.status AS split_status
    FROM salary_payins p JOIN transactions t ON t.id = p.transaction_id
    LEFT JOIN transactions s ON s.id = p.split_id
"""


def account_for(db, uid):
    return db.execute("SELECT * FROM salary_accounts WHERE user_id = ?", (uid,)).fetchone()


def account_details(row):
    if not row:
        return None
    state = "active" if row["account_number"] else "retry_required" if row["provision_error"] else "provisioning"
    return {"provider": row["integration"] or row["provider"], "status": state, "message": row["provision_error"],
            "accountNumber": row["account_number"], "accountName": row["account_name"], "bank": row["bank"],
            "currency": "NGN"}


def supports_wallet_return(row):
    return bool(row and row["account_number"] and row["provider"] == "demo")


def next_date(day, now=None, *, received=False):
    if day is None:
        return None
    today = now or datetime.now(NIGERIA_TIME).date()
    expected = today.replace(day=min(day, monthrange(today.year, today.month)[1]))
    if expected < today or received:
        month = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
        expected = month.replace(day=min(day, monthrange(month.year, month.month)[1]))
    return expected.isoformat()


def payment_details(row):
    state = row["split_status"] or ("queued" if row["eligible"] else "additional_payment")
    return {"id": row["transaction_id"], "reference": row["reference"], "cycle": row["cycle"],
            "amount": major_units(row["amount_minor"]), "confirmedAt": row["created_at"],
            "provider": row["integration"] or row["provider"],
            "status": state, "message": row["last_error"], "splitId": row["split_id"]}


def summary(db, settings, user):
    uid = user["id"]
    payments = db.execute(
        PAYMENTS + " WHERE p.user_id = ? ORDER BY t.rowid DESC LIMIT 24", (uid,),
    ).fetchall()
    queued = db.execute(
        PAYMENTS + " WHERE p.user_id = ? AND p.eligible = 1 AND p.split_id IS NULL ORDER BY p.cycle LIMIT 1", (uid,),
    ).fetchone()
    account = account_for(db, uid)
    today = datetime.now(NIGERIA_TIME).date()
    current_received = db.execute("SELECT 1 FROM salary_payins WHERE user_id = ? AND cycle = ?",
                                  (uid, today.isoformat()[:7])).fetchone() is not None
    day = user["salary_day"]
    expected = next_date(day, today, received=current_received)
    return {"provider": settings.salary_provider, "account": account_details(account),
            "nextExpectedDate": expected, "nextExpectedSplitDate": expected,
            "salaryAwaited": not current_received and day is not None and
                             today.day >= min(day, monthrange(today.year, today.month)[1]),
            "walletReturnSupported": supports_wallet_return(account) and settings.salary_provider == "demo",
            "canProvision": bool(
                user["first_name"] and user["last_name"] and user["country"] == "NG" and user["phone"]
                and kyc_service.verified(db, uid, settings) and settings.salary_provider != "unconfigured"
            ),
            "payments": [payment_details(row) for row in payments],
            "queued": payment_details(queued) if queued else None}


def provision(db, settings, uid):
    provider = settings.salary_provider
    if provider == "unconfigured":
        raise AppError(503, "Configure a salary collection provider before requesting an account.")
    if settings.kyc_mode == "didit":
        kyc_service.refresh(db, uid, settings)
    with transaction(db):
        account = account_for(db, uid)
        member = db.execute("""SELECT * FROM users WHERE id = ? AND email_verified = 1 AND role = 'member'
                              AND closed_at IS NULL""", (uid,)).fetchone()
        if not member or not all((member["first_name"], member["last_name"], member["country"], member["phone"])):
            raise AppError(403, "Complete your profile before requesting a salary account.")
        if member["country"] != "NG":
            raise AppError(403, "Salary accounts are currently supported for Nigerian profiles.")
        split_engine.require_verification(db, settings, uid)
        if account and (account["integration"] or account["provider"]) != provider:
            raise AppError(409, "This salary account is assigned to a different provider configuration.")
        if account and account["account_number"]:
            return False, account_details(account)
        if provider == "demo":
            db.execute(
                """INSERT INTO salary_accounts(user_id, provider, integration, account_number, account_name, bank)
                   VALUES (?, 'demo', 'demo', ?, ?, 'PaySplit Demo')""", (uid, "DEMO-" + uid, member["name"]),
            )
            audit.record(db, uid, "salary_account_provisioned")
            return True, account_details(account_for(db, uid))
        now = datetime.now(timezone.utc)
        lease = (now + timedelta(seconds=60)).isoformat()
        claimed = db.execute(
            """INSERT INTO salary_accounts(user_id, provider, integration, provision_lease) VALUES (?, 'paystack', ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET provision_lease = excluded.provision_lease, provision_error = NULL
               WHERE salary_accounts.account_number IS NULL
               AND (salary_accounts.provision_lease IS NULL OR salary_accounts.provision_lease <= ?)""",
            (uid, provider, lease, now.isoformat()),
        ).rowcount
        if not claimed:
            return False, account_details(account_for(db, uid))

    try:
        details = (paystack.dedicated_account(settings, member) if provider == "paystack"
                   else gateway.for_salary(settings).dedicated_account(settings, member, uid))
        with transaction(db):
            linked = db.execute(
                """UPDATE salary_accounts SET customer_code = ?, provider_account_id = ?, account_number = ?,
                   account_name = ?, bank = ?, integration = ?, provision_lease = NULL, provision_error = NULL
                   WHERE user_id = ? AND provision_lease = ?""",
                (*details, provider, uid, lease),
            ).rowcount
            if not linked:
                raise AppError(409, "Salary account provisioning changed. Refresh and try again.")
            audit.record(db, uid, "salary_account_provisioned")
            return True, account_details(account_for(db, uid))
    except (sqlite3.IntegrityError, AppError) as error:
        failure = error if isinstance(error, AppError) else AppError(409, "This provider account is already assigned in PaySplit.")
        db.execute("""UPDATE salary_accounts SET provision_error = ?, provision_retry_after = ?
                      WHERE user_id = ? AND provision_lease = ?""",
                   (str(failure), int(time.time()) + 300, uid, lease))
        raise failure from None
    finally:
        db.execute("UPDATE salary_accounts SET provision_lease = NULL WHERE user_id = ? AND provision_lease = ?", (uid, lease))


def provision_pending(db, settings):
    if settings.salary_provider == "unconfigured":
        return 0
    ids = db.execute(
        """SELECT u.id FROM users u LEFT JOIN salary_accounts a ON a.user_id = u.id
           WHERE u.role = 'member' AND u.email_verified = 1 AND u.closed_at IS NULL AND u.country = 'NG'
           AND u.phone IS NOT NULL AND u.first_name <> '' AND u.last_name <> ''
           AND a.account_number IS NULL AND COALESCE(a.provision_retry_after, 0) <= ?
           AND (? = 'demo' AND u.kyc = 1 OR EXISTS (
               SELECT 1 FROM kyc_checks k WHERE k.user_id = u.id AND k.provider = ? AND k.status = 'approved'
           )) ORDER BY u.rowid""", (int(time.time()), settings.kyc_mode, settings.kyc_mode),
    ).fetchall()
    created = 0
    for row in ids:
        if kyc_service.verified(db, row["id"], settings):
            try:
                provisioned, _ = provision(db, settings, row["id"])
                created += provisioned
            except AppError:
                continue
        if created >= 10:
            break
    return created


def record_payin(db, account, amount_minor, reference, confirmed_at, *, fee_minor=None):
    """Record a verified deposit and its split eligibility inside the caller's write transaction."""
    try:
        paid = datetime.fromisoformat(confirmed_at.replace("Z", "+00:00"))
        if paid.tzinfo is None:
            raise ValueError
    except (AttributeError, ValueError):
        raise AppError(502, "The payment provider did not supply a valid confirmation date.") from None
    uid, provider = account["user_id"], account["integration"] or account["provider"]
    existing = db.execute(PAYMENTS + " WHERE p.integration = ? AND p.reference = ?", (provider, reference)).fetchone()
    if existing:
        if existing["user_id"] != uid or existing["amount_minor"] != amount_minor:
            raise AppError(409, "This salary reference belongs to a different payment.")
        return False, existing
    if db.execute("SELECT 1 FROM transactions WHERE user_id = ? AND type = 'payin' AND reference = ?",
                  (uid, reference)).fetchone():
        raise AppError(409, "This reference was already recorded by a different payment flow.")

    cycle = paid.astimezone(NIGERIA_TIME).strftime("%Y-%m")
    eligible = not split_id_for_cycle(db, uid, cycle) and not db.execute(
        "SELECT 1 FROM salary_payins WHERE user_id = ? AND cycle = ? AND eligible = 1", (uid, cycle),
    ).fetchone()
    payment_id = ledger.append(
        db, uid, "payin", amount_minor, "Test salary pay-in" if provider == "demo" else "Salary received",
        paid.astimezone(timezone.utc).isoformat(), reference=reference, cycle=cycle, fee_minor=fee_minor,
    )
    db.execute(
        """INSERT INTO salary_payins(transaction_id,user_id,provider,integration,reference,cycle,eligible)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (payment_id, uid, "demo" if provider == "demo" else "paystack", provider, reference, cycle, eligible),
    )
    audit.record(db, uid, "salary_received", payment_id)
    message = "Your monthly split is queued." if eligible else "This payment remains available in your salary account."
    notification_service.record(db, uid, "salary-received-" + payment_id, "Salary received",
                                f"₦{major_units(amount_minor):,.2f} was confirmed. {message}")
    return True, db.execute(PAYMENTS + " WHERE p.transaction_id = ?", (payment_id,)).fetchone()


def receive(db, settings, reference):
    provider = settings.salary_provider
    customer, number, amount, paid_at, fee = gateway.for_salary(settings).verify_salary(settings, reference)
    with transaction(db):
        confirm_deposit(db, provider, customer, number, amount, reference, paid_at, fee_minor=fee)


def sync_hepaid(db, settings, uid):
    account = account_for(db, uid)
    if not account or (account["integration"] or account["provider"]) != "hepaid":
        raise AppError(400, "This account does not use HePaid salary collection.")
    if not account["account_number"] or not account["provider_account_id"]:
        raise AppError(400, "Set up your HePaid salary account before checking for salary.")
    items = hepaid.virtual_account_transactions(settings, "paysplit-salary-" + uid)
    recorded = []
    with transaction(db):
        for item in items:
            if (not isinstance(item, dict) or item.get("status") != "Succeeded"
                    or item.get("currency") != "NGN" or item.get("virtualAccountId") != account["provider_account_id"]
                    or not isinstance(item.get("reference"), str) or not item["reference"]
                    or type(item.get("amountPaid")) is not int or not 0 < item["amountPaid"] <= 10_000_000_000):
                continue
            fee = item.get("fee")
            created, payment = record_payin(
                db, account, item["amountPaid"], item["reference"], item.get("paidAt") or item.get("createdAt"),
                fee_minor=fee if type(fee) is int and 0 <= fee <= item["amountPaid"] else None,
            )
            if created:
                recorded.append(payment_details(payment))
    return {"checked": len(items), "recorded": recorded, "recordedCount": len(recorded)}


def confirm_deposit(db, provider, customer, number, amount, reference, paid_at, *, fee_minor=None):
    """Resolve a confirmed provider event to the owning account before posting the ledger."""
    account = db.execute(
        """SELECT * FROM salary_accounts WHERE integration = ?
           AND (customer_code IS ? OR provider_account_id IS ?)
           AND (? IS NULL OR account_number = ?)""",
        (provider, customer, customer, number, number),
    ).fetchone()
    if account:
        return record_payin(db, account, amount, reference, paid_at, fee_minor=fee_minor)


def run_payment(db, settings, uid, payment_id, *, source, review=None):
    try:
        split_engine.run_confirmed(db, settings, uid, payment_id, source=source, review=review)
    except AppError as error:
        if error.status != 404 and error.code not in {"cycle_closed", "review_required"}:
            db.execute(
                "UPDATE salary_payins SET last_error = ? WHERE user_id = ? AND transaction_id = ? AND split_id IS NULL",
                (str(error), uid, payment_id),
            )
        raise
    row = db.execute(PAYMENTS + " WHERE p.user_id = ? AND p.transaction_id = ?", (uid, payment_id)).fetchone()
    if row is None:
        raise AppError(404, "Confirmed salary payment not found.")
    return payment_details(row)


def run_pending(db, settings):
    jobs = db.execute(
        """SELECT p.user_id, p.transaction_id FROM salary_payins p JOIN users u ON u.id = p.user_id
           WHERE p.eligible = 1 AND p.split_id IS NULL AND u.closed_at IS NULL ORDER BY p.cycle, p.rowid""",
    ).fetchall()
    completed = 0
    for job in jobs:
        try:
            run_payment(db, settings, job["user_id"], job["transaction_id"], source="scheduled")
        except AppError:
            continue
        completed += 1
    return {"completed": completed, "pending": len(jobs) - completed}


def selected_payment(req):
    if "amount" in req.data or "cycle" in req.data:
        raise AppError(400, "Run Now uses the amount and month of the confirmed salary payment.")
    payment_id = req.data.get("paymentId")
    if payment_id is None:
        queued = req.db.execute(
            """SELECT transaction_id FROM salary_payins WHERE user_id = ? AND eligible = 1 AND split_id IS NULL
               ORDER BY cycle LIMIT 1""", (req.uid,),
        ).fetchone()
        if not queued:
            raise AppError(404, "There is no confirmed salary awaiting a split.")
        payment_id = queued["transaction_id"]
    if not isinstance(payment_id, str) or not 1 <= len(payment_id) <= 100:
        raise AppError(400, "Select a confirmed salary payment.")
    return payment_id


def run_now(req):
    return run_payment(req.db, req.settings, req.uid, selected_payment(req), source="manual", review=req.data.get("review"))


def review(req):
    with transaction(req.db, write=False):
        return split_engine.review_confirmed(req.db, req.settings, req.uid, selected_payment(req))
