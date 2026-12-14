import logging
import time
from hashlib import sha256

from .. import links
from ..integrations import email
from ..models.transaction import split_receipt
from ..validation import AppError, major_units, timestamp


def record(db, uid, event_id, title, message, *, split_id=None, required=False):
    db.execute(
        """INSERT INTO notifications(id, user_id, split_id, title, message, created_at, required_email)
           VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING""",
        (event_id, uid, split_id, title, message, timestamp(), required),
    )


def welcome(db, uid, settings):
    link = links.setup_url(settings)
    record(db, uid, "welcome-" + uid, "Welcome to PaySplit",
           f"Your email is confirmed. Sign in to finish setting up your profile: {link}")


def disbursement_receipt(db, payout):
    amount = major_units(payout["amount_minor"])
    record(db, payout["user_id"], "disbursement-" + payout["transaction_id"], "Beneficiary transfer receipt",
           f"A transfer of NGN {amount:,.2f} was confirmed. Open Transactions to view its receipt.",
           split_id=payout["split_id"])


def split_finished(db, split_id, status):
    split = db.execute("SELECT user_id, split_cycle, amount_minor FROM transactions WHERE id = ?", (split_id,)).fetchone()
    titles = {"completed": "Salary split completed", "partial": "Salary split partially completed", "failed": "Salary split failed"}
    details = split_receipt(db, split["user_id"], split_id)
    if "remaining" in details:
        message = (f"Your split for {split['split_cycle']} allocated NGN {details['walletAllocated']:,.2f} to Wallets "
                   f"and confirmed NGN {details['beneficiaryTransferred']:,.2f} in Beneficiary transfers.")
        if details["simulated"]:
            message += f" Simulated transfers total NGN {details['simulated']:,.2f}."
        message += f" NGN {details['remaining']:,.2f} remains from this salary payment."
    elif status == "completed":
        amount = major_units(abs(split["amount_minor"]))
        message = f"Your split for {split['split_cycle']} allocated ₦{amount:,.2f}."
    else:
        message = f"Review the receipt for {split['split_cycle']} for allocation outcomes and the salary remaining."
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
               "Open Verification in PaySplit for the identity and liveness results.", required=True)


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
    if not email.configured(settings):
        return 0
    pending = db.execute(
        """SELECT n.id, n.title, n.message, u.email FROM notifications n JOIN users u ON u.id = n.user_id
           WHERE n.email_sent_at IS NULL AND n.email_after <= ? AND u.closed_at IS NULL
           AND (n.required_email = 1 OR u.email_notifications = 1)
           ORDER BY n.created_at, n.rowid LIMIT 20""",
        (int(time.time()),),
    ).fetchall()
    sent = 0
    for notice in pending:
        now = int(time.time())
        retry_after = now + 300
        claimed = db.execute(
            """UPDATE notifications SET email_after = ?
               WHERE id = ? AND email_sent_at IS NULL AND email_after <= ?
               AND EXISTS (SELECT 1 FROM users u WHERE u.id = notifications.user_id AND u.closed_at IS NULL
                           AND (notifications.required_email = 1 OR u.email_notifications = 1))""",
            (retry_after, notice["id"], now),
        ).rowcount
        if not claimed:
            continue
        try:
            email.send_email(settings, notice["email"], notice["title"], notice["message"],
                             "paysplit-notification-" + notice["id"])
        except AppError as error:
            logging.warning("Could not email notification %s: %s", notice["id"], error)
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
    detailed = "salaryAmount" in receipt or any(entry["payoutReference"] for entry in receipt["allocations"])
    if detailed:
        allocated = receipt["walletAllocated"] + receipt["beneficiaryTransferred"]
        lines = [subject, f"Split status: {split['status']}", f"Successful allocations: NGN {allocated:,.2f}",
                 f"Awaiting confirmation: NGN {receipt['pending']:,.2f}",
                 f"Simulated transfers: NGN {receipt['simulated']:,.2f}", ""]
    else:
        lines = [subject, f"Total distributed: NGN {abs(split['amount']):,.2f}", ""]
    for entry in receipt["allocations"]:
        status = f" ({entry['status'].replace('_', ' ')})" if detailed else ""
        lines.append(f"{entry['description']} ({entry['destination']}): NGN {abs(entry['amount']):,.2f}{status}")
        if entry["outcome"]:
            lines.append(entry["outcome"])
    if "remaining" in receipt:
        lines.append(f"Salary remaining: NGN {receipt['remaining']:,.2f}")
    message = "\n".join(lines)
    key = split_id + "-" + sha256(message.encode()).hexdigest()[:16] if detailed else split_id
    return email.send_receipt(req.settings, req.user["email"], subject, message, key)
