from ..security import new_id


ACCOUNTS = {
    "payin": ("salary_source", "collection"),
    "split": ("collection", "split_clearing"),
    "transfer": ("split_clearing", "beneficiary_allocations"),
    "refund": ("beneficiary_allocations", "collection"),
    "wallet_return": ("savings", "collection"),
}


def append(db, uid, kind, amount_minor, description, created_at, *, reference=None,
           cycle=None, split_id=None, destination=None, rule_type=None, status="completed",
           wallet_account=None, requested_minor=None, outcome=None, wallet_id=None, beneficiary_id=None,
           rule_id=None, priority=None, category=None, available_minor=None, fee_minor=None):
    entry_id = new_id()
    debit, credit = ACCOUNTS[kind]
    if kind == "transfer":
        credit = wallet_account or ("savings" if rule_type == "savings" else credit)
    elif kind == "wallet_return":
        debit = wallet_account
    db.execute(
        """INSERT INTO transactions(id, user_id, reference, split_cycle, split_id, type,
           description, destination, amount_minor, status, created_at, debit_account, credit_account, requested_minor, outcome,
           wallet_id, beneficiary_id, rule_id, rule_priority, destination_category, available_minor, fee_minor)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (entry_id, uid, reference, cycle, split_id, kind, description, destination,
         amount_minor, status, created_at, debit, credit, requested_minor, outcome,
         wallet_id, beneficiary_id, rule_id, priority, category, available_minor, fee_minor),
    )
    if rule_type:
        db.execute("INSERT INTO allocation_types VALUES (?, ?)", (entry_id, rule_type))
    return entry_id
