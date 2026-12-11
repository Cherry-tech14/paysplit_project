from ..security import new_id


ACCOUNTS = {
    "payin": ("salary_source", "collection"),
    "split": ("collection", "split_clearing"),
    "transfer": ("split_clearing", "beneficiary_allocations"),
    "refund": ("beneficiary_allocations", "collection"),
}


def append(db, uid, kind, amount_minor, description, created_at, *, reference=None,
           cycle=None, split_id=None, destination=None, rule_type=None, status="completed"):
    entry_id = new_id()
    debit, credit = ACCOUNTS[kind]
    if kind == "transfer" and rule_type == "savings":
        credit = "savings"
    db.execute(
        """INSERT INTO transactions(id, user_id, reference, split_cycle, split_id, type,
           description, destination, amount_minor, status, created_at, debit_account, credit_account)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (entry_id, uid, reference, cycle, split_id, kind, description, destination,
         amount_minor, status, created_at, debit, credit),
    )
    if rule_type:
        db.execute("INSERT INTO allocation_types VALUES (?, ?)", (entry_id, rule_type))
    return entry_id
