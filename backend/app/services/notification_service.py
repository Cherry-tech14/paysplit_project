from ..integrations import resend
from ..models.transaction import split_receipt
from ..validation import AppError


def email_receipt(req, split_id):
    receipt = split_receipt(req.db, req.uid, split_id)
    if not receipt:
        raise AppError(404, "Split receipt not found.")
    split = receipt["split"]
    subject = f"PaySplit receipt for {split['cycle']}"
    lines = [subject, f"Total distributed: NGN {abs(split['amount']):,.2f}", ""]
    for entry in receipt["allocations"]:
        lines.append(f"{entry['description']} ({entry['destination']}): NGN {abs(entry['amount']):,.2f}")
    return resend.send_receipt(req.settings, req.user["email"], subject, "\n".join(lines), split_id)
