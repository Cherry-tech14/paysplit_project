FIELDS = """
    t.id, t.reference, t.split_id AS splitId, t.split_cycle AS cycle, t.type, t.description,
    t.destination, t.amount_minor / 100.0 AS amount, t.amount_minor AS amountMinor,
    t.status, t.created_at AS createdAt, a.rule_type AS ruleType,
    p.reference AS payoutReference, p.last_error AS payoutMessage
"""
SOURCE = """
    FROM transactions t LEFT JOIN allocation_types a ON a.transaction_id = t.id
    LEFT JOIN payouts p ON p.transaction_id = t.id
"""


def split_id_for_cycle(db, uid, cycle):
    row = db.execute(
        "SELECT id FROM transactions WHERE user_id = ? AND type = 'split' AND split_cycle = ?",
        (uid, cycle),
    ).fetchone()
    return row["id"] if row else None


def history(db, uid):
    rows = db.execute(
        "SELECT " + FIELDS + SOURCE + "WHERE t.user_id = ? ORDER BY t.created_at DESC, t.rowid",
        (uid,),
    )
    return [dict(row) for row in rows]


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
    return {"split": dict(header), "allocations": [dict(row) for row in rows]}
