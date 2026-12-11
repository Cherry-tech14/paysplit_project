import time
from hashlib import sha256

from ..integrations import resend
from ..models.transaction import split_receipt
from ..validation import AppError, major_units, timestamp


def record(db, uid, event_id, title, message, *, split_id=None):
    db.execute(
        """INSERT INTO notifications(id, user_id, split_id, title, message, created_at)
           VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING""",
        (event_id, uid, split_id, title, message, timestamp()),
    )


def split_finished(db, split_id, status):
    split = db.execute("SELECT user_id, split_cycle, amount_minor FROM transactions WHERE id = ?", (split_id,)).fetchone()
    titles = {"completed": "Salary split completed", "partial": "Salary split partially completed", "failed": "Salary split failed"}
    if status == "completed":
        amount = major_units(abs(split["amount_minor"]))
        message = f"Your split for {split['split_cycle']} allocated ₦{amount:,.2f}."
    else:
        message = f"Review the receipt for {split['split_cycle']} to see which allocations were returned."
    record(db, split["user_id"], f"split-{status}-{split_id}", titles[status], message, split_id=split_id)


def payout_returned(db, payout, destination, status):
    amount = major_units(payout["amount_minor"])
    record(db, payout["user_id"], status + "-" + payout["transaction_id"],
           "Transfer failed" if status == "failed" else "Transfer reversed",
           f"The transfer to {destination} was {status}. ₦{amount:,.2f} was returned to your collection wallet.",
           split_id=payout["split_id"])


def payout_delayed(db, payout, destination):
    amount = major_units(payout["amount_minor"])
    record(db, payout["user_id"], "transfer-delayed-" + payout["transaction_id"], "Transfer delayed",
           f"PaySplit will check the transfer to {destination} again. ₦{amount:,.2f} is reserved while it is unresolved.",
           split_id=payout["split_id"])


def verification_result(db, uid, reference, status):
    titles = {"approved": "Verification approved", "declined": "Verification declined", "incomplete": "Verification incomplete"}
    if status in titles:
        reference_hash = sha256(reference.encode()).hexdigest()[:32]
        record(db, uid, f"verification-{uid}-{reference_hash}-{status}", titles[status],
               "Open Verification in PaySplit for the identity and liveness results.")


def unread_count(db, uid):
    return db.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND read_at IS NULL", (uid,)).fetchone()[0]


def latest(db, uid, limit=50):
    return [dict(row) for row in db.execute(
        """SELECT id, split_id AS splitId, title, message, created_at AS createdAt, read_at AS readAt
           FROM notifications WHERE user_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?""", (uid, limit),
    )]


def mark_read(db, uid):
    db.execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL", (timestamp(), uid))


def deliver_pending(db, settings):
    if not (settings.resend_key and settings.email_from):
        return 0
    pending = db.execute(
        """SELECT n.id, n.title, n.message, u.email FROM notifications n JOIN users u ON u.id = n.user_id
           WHERE n.email_sent_at IS NULL AND n.email_after <= ? ORDER BY n.created_at, n.rowid LIMIT 20""",
        (int(time.time()),),
    ).fetchall()
    sent = 0
    for notice in pending:
        now = int(time.time())
        retry_after = now + 300
        claimed = db.execute(
            """UPDATE notifications SET email_after = ?
               WHERE id = ? AND email_sent_at IS NULL AND email_after <= ?""",
            (retry_after, notice["id"], now),
        ).rowcount
        if not claimed:
            continue
        try:
            resend.send_email(settings, notice["email"], notice["title"], notice["message"],
                              "paysplit-notification-" + notice["id"])
        except AppError:
            continue
        sent += db.execute(
            "UPDATE notifications SET email_sent_at = ? WHERE id = ? AND email_after = ?",
            (timestamp(), notice["id"], retry_after),
        ).rowcount
    return sent


def email_receipt(req, split_id):
    receipt = split_receipt(req.db, req.uid, split_id)
    if not receipt:
        raise AppError(404, "Split receipt not found.")
    split = receipt["split"]
    subject = f"PaySplit receipt for {split['cycle']}"
    has_payouts = any(entry["payoutReference"] for entry in receipt["allocations"])
    if has_payouts:
        allocated = major_units(sum(abs(entry["amountMinor"]) for entry in receipt["allocations"]
                                    if entry["status"] not in {"failed", "reversed"}))
        lines = [subject, f"Split status: {split['status']}", f"Total allocated: NGN {allocated:,.2f}", ""]
    else:
        lines = [subject, f"Total distributed: NGN {abs(split['amount']):,.2f}", ""]
    for entry in receipt["allocations"]:
        status = f" ({entry['status'].replace('_', ' ')})" if entry["payoutReference"] else ""
        lines.append(f"{entry['description']} ({entry['destination']}): NGN {abs(entry['amount']):,.2f}{status}")
    message = "\n".join(lines)
    key = split_id + "-" + sha256(message.encode()).hexdigest()[:16] if has_payouts else split_id
    return resend.send_receipt(req.settings, req.user["email"], subject, message, key)
