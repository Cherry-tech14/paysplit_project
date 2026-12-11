from ..security import new_id
from ..validation import major_units, timestamp


def balance_minor(db, uid, account="collection"):
    return db.execute(
        "SELECT COALESCE(SUM(amount_minor), 0) FROM ledger_postings WHERE user_id = ? AND account = ?", (uid, account)
    ).fetchone()[0]


def accounts(db, uid):
    return dict(db.execute("SELECT id, ledger_account FROM wallets WHERE user_id = ?", (uid,)))


def summary(db, uid):
    return {"balance": major_units(balance_minor(db, uid)),
            "savings": major_units(balance_minor(db, uid, "savings")), "currency": "NGN"}


def savings_exists(db, uid):
    return db.execute("SELECT 1 FROM wallets WHERE user_id = ? AND ledger_account = 'savings'", (uid,)).fetchone() is not None


def open_savings(db, uid):
    return db.execute(
        """INSERT INTO wallets(id, user_id, name, category, ledger_account, created_at)
           VALUES (?, ?, 'Savings', 'Savings', 'savings', ?) ON CONFLICT(id) DO NOTHING""",
        ("savings-" + uid, uid, timestamp()),
    ).rowcount == 1


def find(db, uid, wallet_id):
    return db.execute("SELECT * FROM wallets WHERE user_id = ? AND id = ?", (uid, wallet_id)).fetchone()


def details(db, row):
    return {"id": row["id"], "name": row["name"], "category": row["category"], "description": row["description"],
            "target": major_units(row["target_minor"]) if row["target_minor"] is not None else None,
            "balance": major_units(balance_minor(db, row["user_id"], row["ledger_account"]))}


def list_for_user(db, uid):
    return [details(db, row) for row in db.execute("SELECT * FROM wallets WHERE user_id = ? ORDER BY rowid", (uid,))]


def save(db, uid, name, category, target_minor, description, *, wallet_id=None):
    if wallet_id is None:
        wallet_id = new_id()
        db.execute(
            """INSERT INTO wallets(id, user_id, name, category, target_minor, description, ledger_account, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (wallet_id, uid, name, category, target_minor, description, "wallet:" + wallet_id, timestamp()),
        )
    else:
        db.execute("UPDATE wallets SET name = ?, category = ?, target_minor = ?, description = ? WHERE user_id = ? AND id = ?",
                   (name, category, target_minor, description, uid, wallet_id))
    row = find(db, uid, wallet_id)
    return details(db, row) if row is not None else None


def activity_totals(db, row):
    totals = db.execute(
        """SELECT COALESCE(SUM(CASE WHEN type = 'transfer' AND status = 'completed' THEN ABS(amount_minor) ELSE 0 END), 0),
                  COALESCE(SUM(CASE WHEN type = 'wallet_return' THEN amount_minor ELSE 0 END), 0),
                  COALESCE(SUM(CASE WHEN status IN ('pending', 'retrying', 'approval_required') THEN ABS(amount_minor) ELSE 0 END), 0)
           FROM transactions WHERE user_id = ? AND wallet_id = ?""", (row["user_id"], row["id"]),
    ).fetchone()
    return dict(zip(("allocated", "returned", "pending"), map(major_units, totals)))
