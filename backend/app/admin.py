import logging
import re

from . import auth, validation
from .database import transaction
from .integrations import email as email_delivery
from .models import audit, beneficiary, split_rule, transaction as entries, user, wallet
from .security import new_id, password_hash, password_matches
from .services import kyc_service, salary_accounts


def login(req):
    _, email, password = validation.credentials(req.data, False)
    with transaction(req.db):
        account = user.by_email(req.db, email)
        if not account or account["role"] != "admin" or not password_matches(password, account["password_hash"]):
            raise validation.AppError(401, "Email or password is incorrect.")
        return auth.start_account_session(req.db, account, False, req.settings)


def password_reset(req):
    email = validation.email_address(req.data)
    if not email_delivery.configured(req.settings):
        raise validation.AppError(503, "Admin reset email needs a configured sender. The host operator can reset the password.")
    account = user.by_email(req.db, email)
    if account and account["role"] == "admin":
        token = auth.issue_challenge(req.db, account["id"], "password", cooldown=60)
        try:
            if token:
                auth.send_challenge(req.settings, email, token, password=True)
        except validation.AppError:
            logging.warning("Could not send a PaySplit admin password reset email.")
    return 200, {"ok": True}


def set_password(db, uid, password):
    db.execute("UPDATE users SET password_hash = ? WHERE id = ? AND role = 'admin'", (password_hash(password), uid))
    db.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
    db.execute("DELETE FROM auth_challenges WHERE user_id = ? AND purpose = 'password'", (uid,))
    audit.record(db, uid, "admin_password_reset")


def confirm_password_reset(req):
    password = validation.password_field(req.data)
    if password != req.data.get("confirmPassword"):
        raise validation.AppError(400, "The passwords must match.")
    with transaction(req.db):
        uid = auth.consume_challenge(req.db, req.data, "password")
        set_password(req.db, uid, password)
    return 200, {"ok": True}


def profile(req):
    return 200, {**user.public(req.user), **user.onboarding(req.user)}


def update_profile(req):
    first, last = validation.person_names(req.data)
    phone = re.sub(r"[\s()-]", "", validation.text_field(req.data, "phone", "phone number", 32))
    if not re.fullmatch(r"\+[1-9][0-9]{6,14}", phone):
        raise validation.AppError(400, "Enter a phone number with its country code.")
    auth.confirm_current_password(req)
    with transaction(req.db):
        updated = req.db.execute("""UPDATE users SET name = ?, first_name = ?, last_name = ?, phone = ?
                                    WHERE id = ? AND role = 'admin' AND password_hash = ?""",
                                 (first + " " + last, first, last, phone, req.uid, req.user["password_hash"])).rowcount
        if not updated:
            raise validation.AppError(409, "Admin credentials changed. Sign in again before updating your profile.")
        audit.record(req.db, req.uid, "admin_profile_updated")
    return 200, {"ok": True}


def payin_reason(db, settings, row, verified):
    if not verified or not row["email_verified"]:
        return "The user needs approved verification."
    if row["closed_at"]:
        return "This account is closed."
    account = salary_accounts.account_for(db, row["id"])
    if not account or not account["account_number"]:
        return "The user needs a provisioned salary account."
    if settings.salary_provider != "demo" or (account["integration"] or account["provider"]) != "demo":
        return "This provider's test deposits must be confirmed through its sandbox."
    return ""


def overview(req):
    rows = req.db.execute("SELECT id FROM users WHERE role = 'member' AND closed_at IS NULL").fetchall()
    verified = sum(kyc_service.verified(req.db, row["id"], req.settings) for row in rows)
    amounts = dict(req.db.execute(
        """SELECT COALESCE(p.integration, p.provider) AS provider, SUM(t.amount_minor)
           FROM salary_payins p JOIN transactions t ON t.id = p.transaction_id
           GROUP BY COALESCE(p.integration, p.provider)""",
    ))
    demo = amounts.get("demo", 0)
    return 200, {"registeredUsers": len(rows), "verifiedUsers": verified, "unverifiedUsers": len(rows) - verified,
                 "confirmedSalary": validation.major_units(sum(amounts.values()) - demo),
                 "confirmedTestSalary": validation.major_units(demo)}


def list_users(req):
    page = validation.whole_number(req.data.get("page", 1), 1, 100_000, "page")
    search = req.data.get("search", "")
    if not isinstance(search, str) or len(search) > 254:
        raise validation.AppError(400, "Use a name or email to search.")
    search = search.strip().lower()
    rows = req.db.execute(
        """SELECT * FROM users WHERE role = 'member' AND closed_at IS NULL
           AND (instr(lower(name), ?) > 0 OR instr(email, ?) > 0 OR ? = '')
           ORDER BY email LIMIT 51 OFFSET ?""", (search, search, search, (page - 1) * 50),
    ).fetchall()
    users = []
    for row in rows[:50]:
        state = kyc_service.status(req.db, row["id"], req.settings)
        users.append({**user.public(row), "emailVerified": bool(row["email_verified"]), "verification": state["stage"],
                      "payinIneligibleReason": payin_reason(req.db, req.settings, row, state["kyc"])})
    return 200, {"users": users, "hasMore": len(rows) > 50}


def detail(req):
    row = req.db.execute("SELECT * FROM users WHERE id = ? AND role = 'member' AND closed_at IS NULL",
                         (req.resource_id,)).fetchone()
    if not row:
        raise validation.AppError(404, "User not found.")
    uid = row["id"]
    verification = kyc_service.status(req.db, uid, req.settings)
    salary = salary_accounts.summary(req.db, req.settings, row)
    if salary["account"] and salary["account"]["accountNumber"] and salary["account"]["provider"] != "demo":
        salary["account"]["accountNumber"] = "••••••" + salary["account"]["accountNumber"][-4:]
    return 200, {"user": user.public(row), "profile": user.onboarding(row),
                 "verification": verification, "salary": salary,
                 "payinIneligibleReason": payin_reason(req.db, req.settings, row, verification["kyc"]),
                 "balances": wallet.summary(req.db, uid), "wallets": wallet.list_for_user(req.db, uid),
                 "beneficiaries": beneficiary.list_for_user(req.db, uid), "rules": split_rule.list_for_user(req.db, uid),
                 "transactions": entries.history(req.db, uid), "splitHistory": entries.split_history(req.db, uid, limit=10),
                 "auditEvents": audit.history(req.db, uid)}


PAYMENT_VIEW = """
    SELECT p.*, t.amount_minor, t.created_at, u.name AS member_name,
           CASE WHEN u.closed_at IS NULL THEN u.email END AS member_email,
           COALESCE(s.status, CASE WHEN p.eligible THEN 'queued' ELSE 'additional_payment' END) AS split_status,
           r.id AS run_id, r.submitted_at, r.admin_id, actor.name AS admin_name
    FROM salary_payins p JOIN transactions t ON t.id = p.transaction_id JOIN users u ON u.id = p.user_id
    LEFT JOIN transactions s ON s.id = p.split_id LEFT JOIN admin_salary_runs r ON r.payment_id = p.transaction_id
    LEFT JOIN users actor ON actor.id = r.admin_id
"""


def payment_view(row):
    result = {**salary_accounts.payment_details(row), "memberName": row["member_name"],
              "memberEmail": row["member_email"], "userId": row["user_id"]}
    if row["run_id"]:
        result["adminRun"] = {"id": row["run_id"], "adminId": row["admin_id"], "adminName": row["admin_name"],
                              "submittedAt": row["submitted_at"], "submittedAmount": result["amount"]}
    return result


def salary_history(req):
    page = validation.whole_number(req.data.get("page", 1), 1, 100_000, "page")
    search = validation.optional_text(req.data, "search", "search term", 254).lower()
    status = validation.optional_text(req.data, "status", "split status", 30)
    runs_only = req.data.get("runs") == "1"
    start, end = entries.date_range(req.data)
    rows = req.db.execute(
        "SELECT * FROM (" + PAYMENT_VIEW + ") WHERE (? = '' OR instr(lower(member_name || ' ' || "
        "COALESCE(member_email, '') || ' ' || reference || ' ' || COALESCE(admin_name, '')), ?) > 0) "
        "AND (? = '' OR split_status = ?) AND (? = 0 OR run_id IS NOT NULL) "
        "AND (? = '' OR date(created_at, '+1 hour') >= ?) AND (? = '' OR date(created_at, '+1 hour') <= ?) "
        "ORDER BY created_at DESC, transaction_id LIMIT 51 OFFSET ?",
        (search, search, status, status, runs_only, start, start, end, end, (page - 1) * 50),
    ).fetchall()
    return 200, {"payments": [payment_view(row) for row in rows[:50]], "hasMore": len(rows) > 50}


def salary_payment(req):
    row = req.db.execute(PAYMENT_VIEW + " WHERE p.transaction_id = ?", (req.resource_id,)).fetchone()
    if not row:
        raise validation.AppError(404, "Salary payment not found.")
    return 200, {**payment_view(row), "execution": entries.split_receipt(req.db, row["user_id"], row["split_id"])
                 if row["split_id"] else None}


def test_payin(req):
    uid = validation.text_field(req.data, "userId", "user")
    reference = "DEMO-" + validation.text_field(req.data, "reference", "test payment reference", 110)
    amount = validation.minor_units(req.data.get("amount"), "test salary amount", 100_000_000)
    if not req.settings.legacy_demo and req.data.get("confirmed") is not True:
        raise validation.AppError(400, "Review the salary account, split rules and amount before confirming the test pay-in.")
    with transaction(req.db):
        member = req.db.execute("SELECT * FROM users WHERE id = ? AND role = 'member'", (uid,)).fetchone()
        if member is None:
            raise validation.AppError(404, "User not found.")
        reason = payin_reason(req.db, req.settings, member, kyc_service.verified(req.db, uid, req.settings))
        if reason:
            raise validation.AppError(403, reason)
        account = salary_accounts.account_for(req.db, uid)
        now = validation.timestamp()
        created, payment = salary_accounts.confirm_deposit(req.db, "demo", None, account["account_number"], amount,
                                                           reference, now, fee_minor=0)
        if created:
            req.db.execute("""INSERT INTO admin_salary_runs(id, admin_id, user_id, amount_minor, submitted_at, payment_id,
                              provider_reference) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                           (new_id(), req.uid, uid, amount, now, payment["transaction_id"], reference))
            audit.record(req.db, req.uid, "admin_test_salary_payin", payment["transaction_id"])

    result = salary_accounts.payment_details(payment)
    if result["status"] == "queued":
        try:
            result = salary_accounts.run_payment(req.db, req.settings, uid, result["id"], source="scheduled")
        except validation.AppError as error:
            result["message"] = str(error)
    return (201 if created else 200), result
