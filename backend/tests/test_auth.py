import hashlib
import hmac
import json
from dataclasses import replace
from unittest.mock import patch

from backend.app.database import connect
from backend.app.main import dispatch
from backend.tests.support import ApiCase


class AuthTests(ApiCase):
    def test_registration_login_logout_and_validation(self):
        self.assertEqual(self.call("GET", "/api/me")[0], 401)
        self.post("/api/register", {"email": "missing-at", "password": "short"}, 400)
        uid = self.register()
        fields = {"email": "TESTER@EXAMPLE.TEST", "password": "test-password-123"}
        self.post("/api/register", fields, 409)
        with connect(self.settings.database) as db:
            saved = db.execute("SELECT password_hash FROM users WHERE id = ?", (uid,)).fetchone()[0]
            self.assertNotIn(fields["password"], saved)
            self.assertNotEqual(self.token, db.execute("SELECT token_hash FROM sessions").fetchone()[0])
        self.post("/api/logout", expected=200)
        self.assertEqual(self.call("GET", "/api/me")[0], 401)
        self.post("/api/login", {**fields, "password": "incorrect-password"}, 401)
        self.token = self.post("/api/login", fields, 200)["token"]
        self.assertEqual(self.state()["user"], {"id": uid, "name": "Test member", "email": "tester@example.test"})

    def test_beneficiaries_rules_and_balances_are_account_scoped(self):
        self.register()
        person = self.post("/api/beneficiaries", {"name": "Ada", "bank": "Demo", "account": "1234567890"})
        self.assertEqual(person["account"], "••••••7890")
        rule = self.post("/api/rules", {"type": "fixed", "name": "Rent", "value": 1})
        self.post("/api/pay-in", {"amount": 10, "reference": "pay-a"})
        self.register("second@example.test")
        state = self.state()
        self.assertEqual((state["rules"], state["beneficiaries"], state["transactions"]), ([], [], []))
        self.assertEqual(state["balance"], 0)
        self.assertFalse(self.call("DELETE", "/api/rules/" + rule["id"])[1]["ok"])

    @patch("backend.app.integrations.supabase.request_json")
    def test_supabase_confirmation_and_repeated_identity(self, remote):
        self.settings = replace(self.settings, supabase_url="https://example.test", supabase_key="test")
        email = "tester@example.test"
        fields = {"email": email, "password": "test-password-123"}
        remote.return_value = {}
        self.assertTrue(self.post("/api/register", fields, 200)["confirmationRequired"])
        remote.return_value = {"user": {"id": "provider-subject", "email": email}, "access_token": "verified-session"}
        first = self.post("/api/login", fields, 200)
        second = self.post("/api/login", fields, 200)
        self.assertEqual(first["user"], second["user"])
        self.assertNotEqual(first["token"], second["token"])

    def test_hosted_kyc_requires_authenticated_completion_for_this_widget(self):
        self.register()
        self.post("/api/kyc/demo-verify", expected=200)
        self.settings = replace(self.settings, dojah_key="secret", dojah_public_key="public",
                                dojah_app_id="app", dojah_widget="widget")
        self.assertFalse(self.state()["kyc"])
        self.post("/api/kyc/demo-verify", expected=403)
        options = self.post("/api/kyc/start", expected=200)
        event = {"metadata": options["metadata"], "reference_id": "verification-1",
                 "verification_status": "Completed", "widget_id": "widget"}
        self.post("/api/kyc/webhook", event, 403)
        self.assertFalse(self.state()["kyc"])

        def deliver(payload):
            raw = json.dumps(payload).encode()
            signature = hmac.new(b"secret", raw, hashlib.sha256).hexdigest()
            return dispatch(self.settings, "POST", "/api/kyc/webhook", {"X-Dojah-Signature": signature}, raw)

        deliver({**event, "verification_status": "Pending"})
        deliver({**event, "widget_id": "different-widget"})
        self.assertFalse(self.state()["kyc"])
        deliver(event)
        deliver(event)
        self.assertTrue(self.state()["kyc"])
