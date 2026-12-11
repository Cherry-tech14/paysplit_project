from ..security import new_id
from ..validation import timestamp


FIELDS = """
    SELECT r.id, r.name, r.type, r.value_minor / 100.0 AS value, r.value_minor AS valueMinor,
           COALESCE(w.name, b.name, r.destination) AS destination, r.active, r.priority,
           r.beneficiary_id AS beneficiaryId, r.wallet_id AS walletId, r.archived,
           COALESCE(w.category, b.category) AS category, COALESCE(b.narration, '') AS narration,
           CASE WHEN r.archived THEN 'archived' WHEN r.active THEN 'active'
                WHEN r.activated_at IS NOT NULL THEN 'paused' ELSE 'draft' END AS status
    FROM rules r LEFT JOIN wallets w ON w.id = r.wallet_id AND w.user_id = r.user_id
    LEFT JOIN beneficiaries b ON b.id = r.beneficiary_id AND b.user_id = r.user_id
    WHERE r.user_id = ?
"""


def list_for_user(db, uid):
    return [dict(row) for row in db.execute(FIELDS + " ORDER BY r.archived, r.priority, r.rowid", (uid,))]


def find(db, uid, rule_id):
    row = db.execute(FIELDS + " AND r.id = ?", (uid, rule_id)).fetchone()
    return dict(row) if row else None


def for_destination(db, uid, wallet_id, beneficiary_id):
    return db.execute(
        """SELECT id FROM rules WHERE user_id = ? AND archived = 0 AND (wallet_id = ? OR beneficiary_id = ?)""",
        (uid, wallet_id, beneficiary_id),
    ).fetchone()


def create(db, uid, name, kind, value_minor, destination, priority=100, *, beneficiary_id=None, wallet_id=None, active=True):
    rule_id = new_id()
    db.execute(
        """INSERT INTO rules(id, user_id, name, type, value_minor, destination, priority, beneficiary_id, wallet_id, active, activated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (rule_id, uid, name, kind, value_minor, destination, priority, beneficiary_id, wallet_id, active,
         timestamp() if active else None),
    )
    return find(db, uid, rule_id)


def update(db, uid, rule_id, name, kind, value_minor, destination, priority, *, active):
    db.execute("""UPDATE rules SET name = ?, type = ?, value_minor = ?, destination = ?, priority = ?, active = ?,
                  activated_at = COALESCE(activated_at, ?)
                  WHERE user_id = ? AND id = ?""",
               (name, kind, value_minor, destination, priority, active, timestamp() if active else None, uid, rule_id))
    return find(db, uid, rule_id)


def remove(db, uid, rule_id):
    return db.execute("DELETE FROM rules WHERE user_id = ? AND id = ?", (uid, rule_id)).rowcount == 1
