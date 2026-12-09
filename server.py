import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
DB_PATH = Path(os.environ.get("PAYSplit_DB", ROOT / "data" / "paysplit.sqlite3"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
LOCK = threading.RLock()


def connect():
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


with connect() as db:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL, kyc INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS beneficiaries (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), name TEXT NOT NULL,
            bank TEXT NOT NULL, account TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rules (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), name TEXT NOT NULL,
            type TEXT NOT NULL, value REAL NOT NULL, destination TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS transactions (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), reference TEXT,
            split_cycle TEXT, split_id TEXT, type TEXT NOT NULL, description TEXT NOT NULL,
            destination TEXT, amount REAL NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_split_per_cycle ON transactions(user_id, split_cycle)
            WHERE type = 'split' AND split_cycle IS NOT NULL;
        CREATE UNIQUE INDEX IF NOT EXISTS unique_payin_reference ON transactions(user_id, reference)
            WHERE type = 'payin' AND reference IS NOT NULL;
    """)


def now():
    return datetime.now(timezone.utc).isoformat()


def cents(value):
    return round(float(value) + 1e-9, 2)


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    derived = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return f"{salt}:{derived.hex()}"


def password_valid(password, saved):
    salt, _ = saved.split(":", 1)
    return hmac.compare_digest(password_hash(password, salt), saved)


def record(row):
    return dict(row) if row else None


class Handler(BaseHTTPRequestHandler):
    server_version = "PaySplit/0.1"

    def log_message(self, *_args):
        pass

    def send_json(self, status, data):
        payload = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > 1_000_000:
            raise ValueError("Request too large.")
        return json.loads(self.rfile.read(length) or b"{}")

    def user_id(self, db):
        auth = self.headers.get("Authorization", "")
        token = auth.removeprefix("Bearer ")
        if not token:
            return None
        row = db.execute("SELECT user_id FROM sessions WHERE token_hash = ?", (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        return row["user_id"] if row else None

    def do_GET(self):
        path = unquote(self.path.split("?", 1)[0])
        if path == "/api/health":
            return self.send_json(200, {"ok": True, "providerMode": "demo"})
        if path.startswith("/api/"):
            with connect() as db:
                user_id = self.user_id(db)
                if not user_id:
                    return self.send_json(401, {"error": "Sign in to continue."})
                if path == "/api/me":
                    user = record(db.execute("SELECT id, name, email, kyc FROM users WHERE id = ?", (user_id,)).fetchone())
                    transactions = [record(row) for row in db.execute("SELECT id, reference, split_id AS splitId, type, description, destination, amount, status, created_at AS createdAt FROM transactions WHERE user_id = ? ORDER BY created_at DESC", (user_id,))]
                    rules = [record(row) for row in db.execute("SELECT id, name, type, value, destination, active FROM rules WHERE user_id = ? ORDER BY rowid", (user_id,))]
                    beneficiaries = [record(row) for row in db.execute("SELECT id, name, bank, account FROM beneficiaries WHERE user_id = ?", (user_id,))]
                    balance = cents(db.execute("SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE user_id = ? AND type IN ('payin','split')", (user_id,)).fetchone()[0])
                    return self.send_json(200, {"user": {k: user[k] for k in ("id", "name", "email")}, "kyc": bool(user["kyc"]), "balance": balance, "beneficiaries": beneficiaries, "rules": rules, "transactions": transactions})
            return self.send_json(404, {"error": "Not found."})
        relative = "index.html" if path == "/" else path.lstrip("/")
        target = (PUBLIC / relative).resolve()
        if not target.is_relative_to(PUBLIC.resolve()) or not target.is_file():
            return self.send_error(404)
        content = target.read_bytes()
        types = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}
        self.send_response(200)
        self.send_header("Content-Type", types.get(target.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        path = unquote(self.path.split("?", 1)[0])
        try:
            data = self.body()
        except (ValueError, json.JSONDecodeError):
            return self.send_json(400, {"error": "Invalid request body."})
        with LOCK, connect() as db:
            if path in ("/api/register", "/api/login"):
                email, password = str(data.get("email", "")).strip().lower(), str(data.get("password", ""))
                if "@" not in email or len(password) < 10:
                    return self.send_json(400, {"error": "Enter a valid email and password with at least 10 characters."})
                user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
                if path.endswith("register"):
                    if user:
                        return self.send_json(409, {"error": "An account with that email already exists."})
                    uid = secrets.token_hex(12)
                    db.execute("INSERT INTO users(id,name,email,password_hash) VALUES(?,?,?,?)", (uid, str(data.get("name") or "PaySplit member")[:80], email, password_hash(password)))
                else:
                    if not user or not password_valid(password, user["password_hash"]):
                        return self.send_json(401, {"error": "Email or password is incorrect."})
                    uid = user["id"]
                token = secrets.token_urlsafe(32)
                db.execute("INSERT INTO sessions(token_hash,user_id) VALUES(?,?)", (hashlib.sha256(token.encode()).hexdigest(), uid))
                db.commit()
                return self.send_json(200, {"token": token, "user": {"id": uid, "name": data.get("name", ""), "email": email}})
            uid = self.user_id(db)
            if not uid:
                return self.send_json(401, {"error": "Sign in to continue."})
            if path == "/api/logout":
                token = self.headers.get("Authorization", "").removeprefix("Bearer ")
                db.execute("DELETE FROM sessions WHERE token_hash = ?", (hashlib.sha256(token.encode()).hexdigest(),))
                db.commit()
                return self.send_json(200, {"ok": True})
            if path == "/api/beneficiaries":
                name, bank, account = str(data.get("name", "")).strip(), str(data.get("bank", "")).strip(), str(data.get("account", ""))
                if not name or not bank or len(account) != 10 or not account.isdigit():
                    return self.send_json(400, {"error": "Add a name, bank, and valid 10-digit account number."})
                item = {"id": secrets.token_hex(8), "name": name[:80], "bank": bank[:80], "account": "•" * 6 + account[-4:]}
                db.execute("INSERT INTO beneficiaries VALUES(?,?,?,?,?)", (item["id"], uid, item["name"], item["bank"], item["account"]))
                db.commit()
                return self.send_json(201, item)
            if path == "/api/rules":
                try:
                    value = cents(data.get("value"))
                except (ValueError, TypeError):
                    value = 0
                rule_type = data.get("type")
                name = str(data.get("name", "")).strip()
                if not name or rule_type not in ("fixed", "percent", "savings") or value <= 0 or (rule_type == "percent" and value > 100):
                    return self.send_json(400, {"error": "Check the rule details and try again."})
                item = {"id": secrets.token_hex(8), "name": name[:80], "type": rule_type, "value": value, "destination": str(data.get("destination") or "Savings")[:100], "active": True}
                db.execute("INSERT INTO rules(id,user_id,name,type,value,destination) VALUES(?,?,?,?,?,?)", (item["id"], uid, item["name"], item["type"], value, item["destination"]))
                db.commit()
                return self.send_json(201, item)
            if path == "/api/kyc/demo-verify":
                db.execute("UPDATE users SET kyc = 1 WHERE id = ?", (uid,))
                db.commit()
                return self.send_json(200, {"kyc": True})
            if path == "/api/pay-in":
                try:
                    amount = cents(data.get("amount"))
                except (ValueError, TypeError):
                    amount = 0
                if amount <= 0 or amount > 100_000_000:
                    return self.send_json(400, {"error": "Enter a valid pay-in amount."})
                reference = str(data.get("reference") or secrets.token_hex(12))[:120]
                existing = db.execute("SELECT id FROM transactions WHERE user_id=? AND type='payin' AND reference=?", (uid, reference)).fetchone()
                if existing:
                    balance = cents(db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE user_id=? AND type IN ('payin','split')", (uid,)).fetchone()[0])
                    return self.send_json(200, {"duplicate": True, "balance": balance})
                db.execute("INSERT INTO transactions(id,user_id,reference,type,description,amount,status,created_at) VALUES(?,?,?,'payin','Salary pay-in',?,'completed',?)", (secrets.token_hex(8), uid, reference, amount, now()))
                db.commit()
                balance = cents(db.execute("SELECT SUM(amount) FROM transactions WHERE user_id=? AND type IN ('payin','split')", (uid,)).fetchone()[0])
                return self.send_json(201, {"balance": balance})
            if path == "/api/split":
                try:
                    income = cents(data.get("amount"))
                except (ValueError, TypeError):
                    income = 0
                user = db.execute("SELECT kyc FROM users WHERE id=?", (uid,)).fetchone()
                if not user["kyc"]:
                    return self.send_json(403, {"error": "Complete identity verification before disbursing."})
                if income <= 0:
                    return self.send_json(400, {"error": "Enter a valid salary amount."})
                cycle = str(data.get("cycle") or now()[:7])[:40]
                if db.execute("SELECT 1 FROM transactions WHERE user_id=? AND type='split' AND split_cycle=?", (uid, cycle)).fetchone():
                    return self.send_json(409, {"error": "A split already exists for this pay cycle."})
                balance = cents(db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE user_id=? AND type IN ('payin','split')", (uid,)).fetchone()[0])
                if balance < income:
                    return self.send_json(400, {"error": "Your collection balance is too low. Simulate a pay-in first."})
                rules = db.execute("SELECT * FROM rules WHERE user_id=? AND active=1 ORDER BY rowid", (uid,)).fetchall()
                if not rules:
                    return self.send_json(400, {"error": "Add at least one active split rule before running a split."})
                allocations = [cents(income * r["value"] / 100 if r["type"] == "percent" else r["value"]) for r in rules]
                total = cents(sum(allocations))
                if total > income:
                    return self.send_json(400, {"error": f"Your rules total {total:,.2f} and exceed this pay cycle."})
                split_id, timestamp = secrets.token_hex(12), now()
                db.execute("INSERT INTO transactions(id,user_id,split_cycle,type,description,amount,status,created_at) VALUES(?,?,?,'split','Automatic salary split',?,'completed',?)", (split_id, uid, cycle, -total, timestamp))
                for rule, allocation in zip(rules, allocations):
                    db.execute("INSERT INTO transactions(id,user_id,split_id,type,description,destination,amount,status,created_at) VALUES(?,?,?,'transfer',?,?,?,'completed',?)", (secrets.token_hex(8), uid, split_id, rule["name"], rule["destination"], -allocation, timestamp))
                db.commit()
                new_balance = cents(balance - total)
                return self.send_json(201, {"splitId": split_id, "distributed": total, "remaining": cents(income - total), "balance": new_balance})

    def do_DELETE(self):
        path = unquote(self.path.split("?", 1)[0])
        if not path.startswith("/api/rules/"):
            return self.send_json(404, {"error": "Not found."})
        with connect() as db:
            uid = self.user_id(db)
            if not uid:
                return self.send_json(401, {"error": "Sign in to continue."})
            cursor = db.execute("DELETE FROM rules WHERE id=? AND user_id=?", (path.rsplit("/", 1)[-1], uid))
            db.commit()
            return self.send_json(200, {"ok": bool(cursor.rowcount)})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3000"))
    print(f"PaySplit running at http://localhost:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
