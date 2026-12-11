import subprocess
import sqlite3
import sys
from dataclasses import replace
from unittest.mock import patch

from backend.app.config import BACKEND
from backend.app.database import connect, initialize
from backend.app.models.wallet import savings_exists, summary
from backend.tests.support import ApiCase


class LedgerTests(ApiCase):
    def test_original_schema_migrates_and_classifies_existing_savings(self):
        path = self.settings.database.with_name("old.sqlite3")
        with connect(path) as db:
            db.executescript((BACKEND / "migrations/001_schema.sql").read_text())
            db.execute("INSERT INTO users VALUES ('u','Test','old@example.test','unused',1)")
            db.execute("INSERT INTO rules VALUES ('r','u','Reserve','savings',5,'Reserve',1)")
            db.execute("INSERT INTO rules VALUES ('r2','u','Extra reserve','savings',2,'Reserve',1)")
            for ident, kind, amount in (("p", "payin", 15), ("s", "split", -5), ("t", "transfer", -5)):
                db.execute("""INSERT INTO transactions(id,user_id,type,amount,status,created_at,description,destination)
                           VALUES (?,'u',?,?,'completed','2025-01-01','Reserve','Reserve')""",
                           (ident, kind, amount))
        initialize(path)
        initialize(path)
        with connect(path) as db:
            self.assertEqual(summary(db, "u"), {"balance": 10.0, "savings": 5.0, "currency": "NGN"})
            self.assertEqual(db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0], 3)
            self.assertTrue(savings_exists(db, "u"))
            self.assertEqual(db.execute("SELECT value_minor FROM rules WHERE id = 'r'").fetchone()[0], 500)
            rules = db.execute("SELECT wallet_id, active, archived FROM rules ORDER BY id").fetchall()
            self.assertEqual([tuple(rule) for rule in rules], [("savings-u", 1, 0), ("savings-u", 0, 1)])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ledger_postings").fetchone()[0], 6)
            self.assertEqual(db.execute("""SELECT transaction_id FROM ledger_postings GROUP BY transaction_id
                                          HAVING SUM(amount_minor) <> 0 OR COUNT(*) <> 2""").fetchall(), [])
            self.assertEqual(db.execute("SELECT typeof(amount_minor) FROM transactions WHERE id = 't'").fetchone()[0], "integer")
            with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                db.execute("UPDATE transactions SET amount_minor = -200 WHERE id = 't'")

    @patch("backend.app.integrations.resend.request_json", return_value={"id": "email-1"})
    def test_receipt_is_scoped_and_can_be_emailed(self, remote):
        self.settings = replace(self.settings, resend_key="test", email_from="receipts@example.test")
        self.register()
        self.post("/api/kyc/demo-verify", expected=200)
        self.post("/api/pay-in", {"amount": 20})
        self.post("/api/rules", {"type": "fixed", "name": "Food", "value": 5})
        split_id = self.post("/api/split", {"amount": 20, "cycle": "week-1"})["splitId"]
        self.assertEqual(self.post("/api/receipts/email", {"splitId": split_id}, 200)["id"], "email-1")
        _, headers, payload = remote.call_args.args
        self.assertIn(split_id, headers["Idempotency-Key"])
        self.assertEqual(payload["to"], ["tester@example.test"])
        self.assertIn("5.00", payload["text"])
        self.register("other@example.test")
        self.assertEqual(self.call("GET", "/api/receipts/" + split_id)[0], 404)
        self.post("/api/receipts/email", {"splitId": split_id}, 404)

    def test_scheduler_uses_the_same_cycle_guard_as_the_api(self):
        uid = self.register()
        self.post("/api/kyc/demo-verify", expected=200)
        self.post("/api/pay-in", {"amount": 10})
        self.post("/api/rules", {"type": "fixed", "name": "Bills", "value": 2})
        command = [sys.executable, "-B", "-m", "backend.app.tasks.scheduled_splits",
                   "--user-id", uid, "--amount", "10", "--cycle", "monthly"]
        env = {"PAYSplit_DB": str(self.settings.database), "PAYSplit_LEGACY_DEMO": "1"}
        blocked = subprocess.run(command, env={**env, "NINJA_API_KEY": "test"}, cwd=BACKEND.parent,
                                 capture_output=True, text=True)
        self.assertEqual(blocked.returncode, 1)
        self.assertIn("liveness", blocked.stderr)
        self.assertEqual(self.state()["balance"], 10)
        first = subprocess.run(command, env=env, cwd=BACKEND.parent, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.post("/api/split", {"amount": 10, "cycle": "monthly"}, 409)
        self.assertEqual(self.state()["balance"], 8)
