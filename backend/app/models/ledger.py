from ..validation import major_units
from ..security import new_id


def append(db, uid, kind, amount_minor, description, created_at, *, reference=None,
           cycle=None, split_id=None, destination=None, rule_type=None):
    entry_id = new_id()
    db.execute(
        """INSERT INTO transactions(id, user_id, reference, split_cycle, split_id, type,
           description, destination, amount, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'completed', ?)""",
        (entry_id, uid, reference, cycle, split_id, kind, description, destination,
         major_units(amount_minor), created_at),
    )
    if rule_type:
        db.execute("INSERT INTO allocation_types VALUES (?, ?)", (entry_id, rule_type))
    return entry_id
