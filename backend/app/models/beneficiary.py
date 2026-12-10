from ..security import new_id


def name_for_user(db, uid, beneficiary_id):
    row = db.execute(
        "SELECT name FROM beneficiaries WHERE user_id = ? AND id = ?", (uid, beneficiary_id)
    ).fetchone()
    return row["name"] if row else None


def list_for_user(db, uid):
    rows = db.execute(
        "SELECT id, name, bank, account FROM beneficiaries WHERE user_id = ? ORDER BY rowid", (uid,)
    )
    return [dict(row) for row in rows]


def create(db, uid, name, bank, account):
    item = {"id": new_id(), "name": name, "bank": bank, "account": "•" * 6 + account[-4:]}
    db.execute(
        "INSERT INTO beneficiaries(id, user_id, name, bank, account) VALUES (?, ?, ?, ?, ?)",
        (item["id"], uid, name, bank, item["account"]),
    )
    return item
