from datetime import date

from ..validation import AppError, major_units, optional_text


FIELDS = """
    t.id, t.id AS ledgerReference, COALESCE(t.reference, t.id) AS reference,
    t.split_id AS splitId, t.split_cycle AS cycle, t.type, t.description,
    CASE t.type WHEN 'payin' THEN 'salary_received' WHEN 'transfer' THEN
         CASE WHEN t.wallet_id IS NOT NULL THEN 'wallet_allocation' ELSE 'beneficiary_transfer' END
         ELSE t.type END AS kind,
    CASE t.type WHEN 'wallet_return' THEN t.destination WHEN 'payin' THEN 'Salary deposit'
         WHEN 'refund' THEN 'Beneficiary payout' ELSE 'Salary account' END AS source,
    CASE WHEN t.type IN ('payin', 'refund', 'wallet_return') THEN 'Salary account' ELSE t.destination END AS destination,
    t.amount_minor / 100.0 AS amount, t.amount_minor AS amountMinor,
    t.status, t.created_at AS createdAt, a.rule_type AS ruleType, t.outcome,
    t.requested_minor / 100.0 AS requestedAmount, t.requested_minor AS requestedMinor,
    (t.debit_account = 'collection' OR t.credit_account = 'collection') AS affectsSalaryAccount,
    CASE WHEN t.credit_account = 'collection' THEN ABS(t.amount_minor)
         WHEN t.debit_account = 'collection' THEN -ABS(t.amount_minor) ELSE 0 END AS salaryMovementMinor,
    t.wallet_id AS walletId, t.beneficiary_id AS beneficiaryId, t.rule_id AS ruleId,
    t.rule_priority AS priority, t.destination_category AS category,
    t.available_minor / 100.0 AS availableAmount, t.fee_minor / 100.0 AS fee,
    p.reference AS payoutReference, p.last_error AS payoutMessage,
    COALESCE(p.reference, CASE WHEN COALESCE(received.integration, received.provider) IN ('paystack', 'hepaid')
                               THEN received.reference
                               WHEN t.type = 'refund' THEN t.reference END) AS providerReference,
    COALESCE(received.transaction_id, origin.transaction_id) AS salaryPaymentId
"""
SOURCE = """
    FROM transactions t LEFT JOIN allocation_types a ON a.transaction_id = t.id
    LEFT JOIN payouts p ON p.transaction_id = t.id
    LEFT JOIN salary_payins received ON received.transaction_id = t.id
    LEFT JOIN salary_payins origin ON origin.split_id = COALESCE(t.split_id, t.id)
"""


def split_id_for_cycle(db, uid, cycle):
    row = db.execute(
        "SELECT id FROM transactions WHERE user_id = ? AND type = 'split' AND split_cycle = ?",
        (uid, cycle),
    ).fetchone()
    return row["id"] if row else None


def date_range(filters):
    result = []
    for key in ("from", "to"):
        value = optional_text(filters, key, "date", 10)
        try:
            result.append(date.fromisoformat(value).isoformat() if value else "")
        except ValueError:
            raise AppError(400, "Enter a date in YYYY-MM-DD format.") from None
    if all(result) and result[0] > result[1]:
        raise AppError(400, "The start date must come before or match the end date.")
    return tuple(result)


def history(db, uid, filters=None, *, limit=-1):
    filters = filters or {}
    clauses = ["1 = 1"]
    args = [uid]
    keys = ("kind", "status", "walletId", "beneficiaryId", "ruleId")
    for key in keys:
        value = optional_text(filters, key, key, 120)
        if value:
            clauses.append(key + " = ?")
            args.append(value)
    start, end = date_range(filters)
    for date_value, operator in ((start, ">="), (end, "<=")):
        if date_value:
            clauses.append("date(createdAt, '+1 hour') " + operator + " ?")
            args.append(date_value)
    query = optional_text(filters, "query", "search term", 120).lower()
    if query:
        clauses.append("instr(lower(description || ' ' || reference || ' ' || COALESCE(providerReference, '') || ' ' "
                       "|| COALESCE(destination, '')), ?) > 0")
        args.append(query)
    rows = db.execute(
        "SELECT * FROM (SELECT " + FIELDS + ", t.rowid AS sortOrder " + SOURCE + "WHERE t.user_id = ?) WHERE "
        + " AND ".join(clauses) + " ORDER BY createdAt DESC, sortOrder LIMIT ?", (*args, limit),
    )
    return [{key: value for key, value in dict(row).items() if key != "sortOrder"} for row in rows]


def split_receipt(db, uid, split_id):
    header = db.execute(
        "SELECT " + FIELDS + SOURCE + "WHERE t.user_id = ? AND t.id = ? AND t.type = 'split'",
        (uid, split_id),
    ).fetchone()
    if not header:
        return None
    rows = db.execute(
        "SELECT " + FIELDS + SOURCE + "WHERE t.user_id = ? AND t.split_id = ? AND t.type = 'transfer' ORDER BY t.rowid",
        (uid, split_id),
    )
    allocations = [dict(row) for row in rows]
    summary = {
        "walletAllocated": major_units(sum(-r["amountMinor"] for r in allocations
                                           if r["walletId"] and r["status"] == "completed")),
        "beneficiaryTransferred": major_units(sum(-r["amountMinor"] for r in allocations
                                                   if r["payoutReference"] and r["status"] == "completed")),
        "simulated": major_units(sum(-r["amountMinor"] for r in allocations if r["status"] == "simulated")),
        "pending": major_units(sum(-r["amountMinor"] for r in allocations
                                   if r["status"] in {"pending", "retrying", "approval_required"})),
    }
    receipt = {"split": dict(header), "allocations": allocations, **summary}
    salary = db.execute(
        """SELECT t.amount_minor FROM salary_payins p JOIN transactions t ON t.id = p.transaction_id
           WHERE p.split_id = ? AND p.user_id = ?""", (split_id, uid),
    ).fetchone()
    income_minor = salary[0] if salary else header["requestedMinor"]
    if income_minor is not None:
        refunded = db.execute("SELECT COALESCE(SUM(amount_minor), 0) FROM transactions WHERE split_id = ? AND type = 'refund'",
                              (split_id,)).fetchone()[0]
        receipt.update(salaryAmount=major_units(income_minor), remaining=major_units(income_minor + header["amountMinor"] + refunded))
    return receipt


def split_history(db, uid, *, limit=51, offset=0):
    ids = db.execute("""SELECT id FROM transactions WHERE user_id = ? AND type = 'split'
                        ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?""", (uid, limit, offset))
    return [{key: value for key, value in split_receipt(db, uid, row[0]).items() if key != "allocations"} for row in ids]


def find(db, uid, entry_id):
    row = db.execute("SELECT " + FIELDS + SOURCE + "WHERE t.user_id = ? AND t.id = ?", (uid, entry_id)).fetchone()
    return dict(row) if row else None
