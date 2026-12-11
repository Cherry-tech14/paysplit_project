from ..security import new_id


def find(db, uid, beneficiary_id):
    return db.execute(
        """SELECT name, account, paystack_recipient_code IS NOT NULL AS payoutLinked
           FROM beneficiaries WHERE user_id = ? AND id = ?""", (uid, beneficiary_id)
    ).fetchone()


def name_for_user(db, uid, beneficiary_id):
    row = find(db, uid, beneficiary_id)
    return row["name"] if row else None


def list_for_user(db, uid):
    rows = db.execute(
        """SELECT id, name, bank, account, paystack_recipient_code IS NOT NULL AS payoutLinked
           FROM beneficiaries WHERE user_id = ? ORDER BY rowid""", (uid,)
    )
    return [{**row, "payoutLinked": bool(row["payoutLinked"])} for row in rows]


def create(db, uid, name, bank, account, *, recipient_code=None):
    item = {"id": new_id(), "name": name, "bank": bank, "account": "•" * 6 + account[-4:],
            "payoutLinked": bool(recipient_code)}
    db.execute(
        """INSERT INTO beneficiaries(id, user_id, name, bank, account, paystack_recipient_code)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (item["id"], uid, name, bank, item["account"], recipient_code),
    )
    return item


def payout_codes(db, uid):
    rows = db.execute(
        """SELECT id, paystack_recipient_code FROM beneficiaries
           WHERE user_id = ? AND paystack_recipient_code IS NOT NULL""", (uid,)
    )
    return dict(rows)


def link_payout(db, uid, beneficiary_id, bank, recipient_code):
    return db.execute(
        """UPDATE beneficiaries SET bank = ?, paystack_recipient_code = ?
           WHERE user_id = ? AND id = ? AND paystack_recipient_code IS NULL""",
        (bank, recipient_code, uid, beneficiary_id),
    ).rowcount == 1
