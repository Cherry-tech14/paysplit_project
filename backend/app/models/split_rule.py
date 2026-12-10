from ..security import new_id


def list_for_user(db, uid):
    rows = db.execute(
        """SELECT id, name, type, value, destination, active, beneficiary_id AS beneficiaryId
           FROM rules WHERE user_id = ? ORDER BY rowid""",
        (uid,),
    )
    return [dict(row) for row in rows]


def create(db, uid, name, kind, value, destination, *, beneficiary_id=None):
    rule_id = new_id()
    db.execute(
        "INSERT INTO rules(id, user_id, name, type, value, destination, beneficiary_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (rule_id, uid, name, kind, value, destination, beneficiary_id),
    )
    return {"id": rule_id, "name": name, "type": kind, "value": value, "destination": destination,
            "active": True, "beneficiaryId": beneficiary_id}


def remove(db, uid, rule_id):
    return db.execute("DELETE FROM rules WHERE user_id = ? AND id = ?", (uid, rule_id)).rowcount == 1
