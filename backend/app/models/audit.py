from ..validation import timestamp


def record(db, uid, action, related_id=None):
    db.execute("INSERT INTO audit_events(user_id, action, related_id, created_at) VALUES (?, ?, ?, ?)",
               (uid, action, related_id, timestamp()))


def history(db, uid):
    return [dict(row) for row in db.execute(
        "SELECT action, related_id AS relatedId, created_at AS createdAt FROM audit_events WHERE user_id = ? ORDER BY id DESC",
        (uid,),
    )]
