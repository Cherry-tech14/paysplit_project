from ..security import new_id
from ..validation import major_units


def list_for_user(db, uid):
    rows = db.execute(
        """SELECT id, name, type, value_minor / 100.0 AS value, value_minor AS valueMinor,
                  destination, active, priority, beneficiary_id AS beneficiaryId
           FROM rules WHERE user_id = ? ORDER BY priority, rowid""",
        (uid,),
    )
    return [dict(row) for row in rows]


def create(db, uid, name, kind, value_minor, destination, priority=100, *, beneficiary_id=None):
    rule_id = new_id()
    db.execute(
        """INSERT INTO rules(id, user_id, name, type, value_minor, destination, priority, beneficiary_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (rule_id, uid, name, kind, value_minor, destination, priority, beneficiary_id),
    )
    return {"id": rule_id, "name": name, "type": kind, "value": major_units(value_minor), "valueMinor": value_minor,
            "destination": destination,
            "active": True, "priority": priority, "beneficiaryId": beneficiary_id}


def remove(db, uid, rule_id):
    return db.execute("DELETE FROM rules WHERE user_id = ? AND id = ?", (uid, rule_id)).rowcount == 1
