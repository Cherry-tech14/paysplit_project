from ..validation import major_units


def balance_minor(db, uid):
    return db.execute(
        """SELECT COALESCE(SUM(CAST(ROUND(amount * 100) AS INTEGER)), 0)
           FROM transactions WHERE user_id = ? AND type IN ('payin', 'split')""", (uid,)
    ).fetchone()[0]


def summary(db, uid):
    savings = db.execute(
        """SELECT COALESCE(SUM(-CAST(ROUND(t.amount * 100) AS INTEGER)), 0)
           FROM transactions t JOIN allocation_types a ON a.transaction_id = t.id
           WHERE t.user_id = ? AND t.type = 'transfer' AND a.rule_type = 'savings'""", (uid,)
    ).fetchone()[0]
    return {"balance": major_units(balance_minor(db, uid)), "savings": major_units(savings), "currency": "NGN"}
