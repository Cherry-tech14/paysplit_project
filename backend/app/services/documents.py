import csv
from dataclasses import dataclass
from io import StringIO
from textwrap import wrap

from ..models import transaction
from ..validation import AppError, major_units


@dataclass(frozen=True)
class Download:
    filename: str
    content: bytes
    content_type: str = "application/pdf"


def pdf_text(line):
    value = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return ("(" + value + ") Tj").encode("cp1252", errors="replace")


def pdf(title, lines):
    lines = [part for line in lines for part in (wrap(line, width=88) or [""])]
    pages = [lines[start:start + 45] for start in range(0, len(lines), 45)] or [[]]
    kids = " ".join(f"{4 + i * 2} 0 R" for i in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {len(pages)} /Kids [{kids}] >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for i, page in enumerate(pages, start=1):
        commands = [b"BT /F1 17 Tf 48 792 Td", pdf_text(title), b"/F1 10 Tf 15 TL", b"0 -28 Td",
                    pdf_text(f"Page {i} of {len(pages)}")]
        for line in page:
            commands.extend((b"T*", pdf_text(line)))
        commands.append(b"ET")
        stream = b"\n".join(commands)
        objects.extend((
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {3 + i * 2} 0 R >>".encode(),
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
        ))
    result = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(result))
        result.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    start_xref = len(result)
    result.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        result.extend(f"{offset:010d} 00000 n \n".encode())
    result.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{start_xref}\n%%EOF\n".encode())
    return bytes(result)


def entry_lines(entry):
    lines = [f"{entry['createdAt']}   {entry['description']}   NGN {entry['amount']:,.2f}",
             f"{entry['status'].replace('_', ' ').title()}   Reference {entry['ledgerReference']}",
             "Type " + entry["kind"].replace("_", " "), "Source " + (entry["source"] or "Wallet")]
    if entry["destination"]:
        lines.append("Destination " + entry["destination"])
    if entry["providerReference"]:
        lines.append("Provider reference " + entry["providerReference"])
    elif entry["reference"] != entry["ledgerReference"]:
        lines.append("Payment reference " + entry["reference"])
    if entry["fee"] is not None:
        lines.append(f"Reported fee NGN {entry['fee']:,.2f}")
    if entry["priority"] is not None:
        lines.append(f"Priority {entry['priority']}")
    if entry["outcome"]:
        lines.append(f"Requested NGN {entry['requestedAmount']:,.2f}. {entry['outcome']}")
        if entry["availableAmount"] is not None:
            lines.append(f"Available at this priority NGN {entry['availableAmount']:,.2f}")
    return lines


def statement_data(req):
    start, end = transaction.date_range(req.data)
    entries = [{**row, "amount": major_units(row["salaryMovementMinor"])}
               for row in transaction.history(req.db, req.uid, {"from": start, "to": end}) if row["affectsSalaryAccount"]]
    opening = 0
    if start:
        opening = req.db.execute(
            """SELECT COALESCE(SUM(p.amount_minor), 0) FROM ledger_postings p
               JOIN transactions t ON t.id = p.transaction_id WHERE p.user_id = ? AND p.account = 'collection'
               AND date(t.created_at, '+1 hour') < ?""", (req.uid, start),
        ).fetchone()[0]
    credits = sum(max(row["salaryMovementMinor"], 0) for row in entries)
    debits = sum(max(-row["salaryMovementMinor"], 0) for row in entries)
    totals = {"Opening balance": opening, "Total credits": credits, "Total debits": debits,
              "Closing balance": opening + credits - debits}
    return entries, totals, start, end


def statement(req):
    entries, totals, start, end = statement_data(req)
    lines = [req.user["name"], f"Period {start or 'Beginning'} through {end or 'Latest'} (Nigeria)", ""]
    if not end:
        lines.append(f"Current salary account balance NGN {major_units(totals['Closing balance']):,.2f}")
    lines.extend(f"{label} NGN {major_units(value):,.2f}" for label, value in totals.items())
    lines.append("")
    for entry in reversed(entries):
        lines.extend((*entry_lines(entry), ""))
    if not entries:
        lines.append("There are no salary account entries.")
    return 200, Download("paysplit-statement.pdf", pdf("PaySplit salary account statement", lines))


def csv_text(text):
    value = str(text or "")
    return "'" + value if value.lstrip("\ufeff \t\r\n")[:1] in {"=", "+", "-", "@"} else value


def statement_csv(req):
    entries, totals, start, end = statement_data(req)
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("Period start (Nigeria)", start))
    writer.writerow(("Period end (Nigeria)", end))
    writer.writerows((label + " (NGN)", f"{major_units(value):.2f}") for label, value in totals.items())
    writer.writerow(())
    writer.writerow(("Date (UTC)", "Ledger reference", "Description", "Type", "Source", "Destination",
                     "Provider reference", "Amount (NGN)", "Reported fee (NGN)", "Status"))
    for row in reversed(entries):
        text = [row[key] for key in ("createdAt", "ledgerReference", "description", "kind", "source", "destination", "providerReference")]
        writer.writerow([*map(csv_text, text), f"{row['amount']:.2f}",
                         f"{row['fee']:.2f}" if row["fee"] is not None else "", row["status"]])
    return 200, Download("paysplit-statement.csv", output.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8")


def receipt(req):
    entry = transaction.find(req.db, req.uid, req.resource_id)
    if entry is None:
        raise AppError(404, "Transaction not found.")
    if entry["type"] != "split" and entry["status"] not in {"completed", "simulated"}:
        raise AppError(409, "A receipt is available when this transaction succeeds.")
    lines = [req.user["name"], "", *entry_lines(entry)]
    title = "PaySplit transaction receipt"
    if entry["type"] == "split":
        title = "PaySplit salary split receipt"
        details = transaction.split_receipt(req.db, req.uid, req.resource_id)
        if "salaryAmount" in details:
            lines.extend((f"Salary NGN {details['salaryAmount']:,.2f}", f"Remaining NGN {details['remaining']:,.2f}"))
        for allocation in details["allocations"]:
            lines.extend(("", *entry_lines(allocation)))
    return 200, Download("paysplit-receipt.pdf", pdf(title, lines))
