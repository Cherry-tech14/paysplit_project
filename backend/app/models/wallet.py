from ..validation import major_units, timestamp


def balance_minor(db, uid, account="collection"):
    return db.execute(
        "SELECT COALESCE(SUM(amount_minor), 0) FROM ledger_postings WHERE user_id = ? AND account = ?", (uid, account)
    ).fetchone()[0]


def summary(db, uid):
    return {"balance": major_units(balance_minor(db, uid)),
            "savings": major_units(balance_minor(db, uid, "savings")), "currency": "NGN"}


def savings_exists(db, uid):
    return db.execute("SELECT 1 FROM savings_wallets WHERE user_id = ?", (uid,)).fetchone() is not None


def open_savings(db, uid):
    return db.execute("INSERT INTO savings_wallets(user_id, created_at) VALUES (?, ?) ON CONFLICT(user_id) DO NOTHING",
                      (uid, timestamp())).rowcount == 1
