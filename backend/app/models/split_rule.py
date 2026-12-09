from ..security import new_id


def list_for_user(db, uid):
    rows = db.execute(
        "SELECT id, name, type, value, destination, active FROM rules WHERE user_id = ? ORDER BY rowid",
        (uid,),
    )
    return [dict(row) for row in rows]


def create(db, uid, name, kind, value, destination):
    rule_id = new_id()
    db.execute(
        "INSERT INTO rules(id, user_id, name, type, value, destination) VALUES (?, ?, ?, ?, ?, ?)",
        (rule_id, uid, name, kind, value, destination),
    )
    return {"id": rule_id, "name": name, "type": kind, "value": value, "destination": destination, "active": True}


def remove(db, uid, rule_id):
    return db.execute("DELETE FROM rules WHERE user_id = ? AND id = ?", (uid, rule_id)).rowcount == 1
