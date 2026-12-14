import hashlib
import hmac
import json
from dataclasses import replace
from unittest.mock import patch

from backend.app.database import connect
from backend.app.main import dispatch
from backend.tests.support import ApiCase


class AccountDeletionTests(ApiCase):
    def test_delete_scopes_the_cleanup_to_the_signed_in_account(self):
        self.assertEqual(self.call("DELETE", "/api/account")[0], 401)
        uid = self.register()
        first_session = self.token
        fields = {"email": "tester@example.test", "password": "test-password-123"}
        second_session = self.post("/api/login", fields, 200)["token"]
        other_uid = self.register("other@example.test")
        other_session = self.token
        self.post("/api/pay-in", {"amount": 25})

        self.token = first_session
        self.post("/api/kyc/demo-verify", expected=200)
        self.post("/api/pay-in", {"amount": 1000})
        recipient = self.post("/api/beneficiaries", {"name": "Test Recipient", "bank": "Test Bank", "account": "0000000000"})
        self.post("/api/rules", {"type": "fixed", "value": 200, "beneficiaryId": recipient["id"]})
        split_id = self.post("/api/split", {"amount": 1000})["splitId"]
        with connect(self.settings.database) as db:
            entry = db.execute("SELECT id FROM transactions WHERE split_id = ?", (split_id,)).fetchone()["id"]
            db.execute(
                """INSERT INTO payouts(transaction_id, reference, recipient_code, amount_minor, lease_until)
                   VALUES (?, 'payout-fixture', 'RCP_fixture', 20000, '2999-01-01T00:00:00+00:00')""", (entry,)
            )
            db.execute("INSERT INTO checkout_intents(reference,user_id,amount_minor) VALUES ('checkout-fixture',?,100000)", (uid,))
            db.execute("""INSERT INTO salary_split_jobs(user_id,cycle,reference,amount_minor)
                          VALUES (?,'2026-12','checkout-fixture',100000)""", (uid,))
            db.execute("INSERT INTO kyc_requests(user_id,nonce) VALUES (?,'legacy-fixture')", (uid,))
            db.execute("""INSERT INTO kyc_checks(user_id,provider,workflow,reference,status,updated_at)
                          VALUES (?,'didit','test-flow','verification-fixture','pending','2026-12-01')""", (uid,))

        self.assertEqual(self.call("DELETE", "/api/account")[0], 409)
        self.assertEqual(self.state()["balance"], 800)
        with connect(self.settings.database) as db:
            db.execute("UPDATE payouts SET lease_until = '2000-01-01T00:00:00+00:00' WHERE transaction_id = ?", (entry,))
        self.assertEqual(self.call("DELETE", "/api/account", {"userId": other_uid}), (200, {"ok": True}))

        for token in (first_session, second_session):
            self.token = token
            self.assertEqual(self.call("GET", "/api/me")[0], 401)
        self.post("/api/login", fields, 401)
        self.token = other_session
        self.assertEqual((self.state()["user"]["id"], self.state()["balance"]), (other_uid, 25))
        with connect(self.settings.database) as db:
            for table in ("sessions", "rules", "beneficiaries", "transactions", "kyc_requests", "kyc_checks",
                          "checkout_intents", "salary_split_jobs"):
                self.assertEqual(db.execute("SELECT count(*) FROM " + table + " WHERE user_id = ?", (uid,)).fetchone()[0], 0)
            self.assertIsNone(db.execute("SELECT 1 FROM users WHERE id = ?", (uid,)).fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM payouts WHERE transaction_id = ?", (entry,)).fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM allocation_types WHERE transaction_id = ?", (entry,)).fetchone())
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertNotEqual(self.register(), uid)
        self.assertEqual(self.state()["balance"], 0)

    @patch("backend.app.integrations.supabase.request_json")
    def test_a_deleted_hosted_identity_cannot_recreate_the_account(self, remote):
        self.settings = replace(self.settings, configured_auth_provider="supabase",
                                supabase_url="https://example.test", supabase_key="test")
        fields = {"email": "tester@example.test", "password": "test-password-123"}
        identity = {"id": "original-provider-identity", "email": fields["email"]}
        remote.return_value = {"user": identity, "access_token": "verified-session"}
        account = self.post("/api/login", fields, 200)
        self.token = account["token"]
        self.assertEqual(self.call("DELETE", "/api/account"), (200, {"ok": True}))
        self.assertEqual(self.post("/api/login", fields, 401)["code"], "account_deleted")
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM users").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM auth_identities").fetchone()[0], 0)
            saved = db.execute("SELECT subject_hash FROM deleted_auth_identities").fetchone()[0]
            self.assertEqual(saved, hashlib.sha256(identity["id"].encode()).hexdigest())
        identity["id"] = "replacement-provider-identity"
        self.assertNotEqual(self.post("/api/login", fields, 200)["user"]["id"], account["user"]["id"])

    @patch("backend.app.integrations.paystack.verify")
    def test_checkout_webhook_can_finish_after_account_deletion(self, verify):
        uid = self.register()
        self.settings = replace(self.settings, paystack_key="sk_test_deletion_fixture")
        with connect(self.settings.database) as db:
            db.execute("INSERT INTO checkout_intents(reference,user_id,amount_minor) VALUES ('old-checkout',?,100000)", (uid,))

        def remove_during_verification(*_):
            self.assertEqual(self.call("DELETE", "/api/account"), (200, {"ok": True}))

        verify.side_effect = remove_during_verification
        raw = json.dumps({"event": "charge.success", "data": {"domain": "test", "reference": "old-checkout"}}).encode()
        signature = hmac.new(self.settings.paystack_key.encode(), raw, hashlib.sha512).hexdigest()
        self.assertEqual(dispatch(self.settings, "POST", "/api/payments/webhook", {"X-Paystack-Signature": signature}, raw),
                         (200, {"ok": True}))
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM transactions").fetchone()[0], 0)
