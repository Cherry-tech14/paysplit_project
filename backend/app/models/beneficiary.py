from ..security import new_id
from ..validation import timestamp


FIELDS = """id, name, category, bank, account, account_name AS accountName, bank_code AS bankCode,
            narration, created_at AS createdAt, paystack_recipient_code IS NOT NULL AS payoutLinked"""


def find(db, uid, beneficiary_id):
    return db.execute(
        "SELECT " + FIELDS + " FROM beneficiaries WHERE user_id = ? AND id = ?", (uid, beneficiary_id)
    ).fetchone()


def name_for_user(db, uid, beneficiary_id):
    row = find(db, uid, beneficiary_id)
    return row["name"] if row else None


def list_for_user(db, uid):
    rows = db.execute(
        "SELECT " + FIELDS + " FROM beneficiaries WHERE user_id = ? ORDER BY rowid", (uid,)
    )
    return [{**row, "payoutLinked": bool(row["payoutLinked"])} for row in rows]


def create(db, uid, name, bank, account, *, category="Other", recipient_code=None, account_name=None,
           bank_code=None, narration=""):
    beneficiary_id = new_id()
    db.execute(
        """INSERT INTO beneficiaries(id, user_id, name, bank, account, category, paystack_recipient_code,
           account_name, bank_code, narration, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (beneficiary_id, uid, name, bank, "•" * 6 + account[-4:], category, recipient_code, account_name, bank_code, narration, timestamp()),
    )
    item = dict(find(db, uid, beneficiary_id))
    item["payoutLinked"] = bool(item["payoutLinked"])
    return item


def update(db, uid, beneficiary_id, name, category, narration):
    return db.execute("UPDATE beneficiaries SET name = ?, category = ?, narration = ? WHERE user_id = ? AND id = ?",
                      (name, category, narration, uid, beneficiary_id)).rowcount == 1


def replace_payment_details(db, uid, beneficiary_id, bank, account, recipient_code, account_name, bank_code):
    db.execute("""UPDATE beneficiaries SET bank = ?, account = ?, paystack_recipient_code = ?, account_name = ?, bank_code = ?
                  WHERE user_id = ? AND id = ?""",
               (bank, "•" * 6 + account[-4:], recipient_code, account_name, bank_code, uid, beneficiary_id))
    db.execute("UPDATE rules SET active = 0 WHERE user_id = ? AND beneficiary_id = ?", (uid, beneficiary_id))


def remove(db, uid, beneficiary_id):
    db.execute("DELETE FROM rules WHERE user_id = ? AND beneficiary_id = ?", (uid, beneficiary_id))
    return db.execute("DELETE FROM beneficiaries WHERE user_id = ? AND id = ?", (uid, beneficiary_id)).rowcount == 1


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
