from dataclasses import replace
from unittest.mock import patch

from backend.app.database import connect
from backend.app.integrations.didit import SESSIONS
from backend.app.integrations.http_client import ProviderRejection
from backend.app.validation import AppError
from backend.tests.support import ApiCase


class VerificationTests(ApiCase):
    def setUp(self):
        super().setUp()
        self.uid = self.register()
        self.local = self.settings
        self.settings = replace(self.local, ninja_configured=True, didit_key="sandbox-test-key", didit_workflow="ng-flow")
        self.session = {"session_id": "first", "workflow_id": "ng-flow", "vendor_data": self.uid,
                        "url": "https://verify.didit.me/session/first"}
        self.identity = {"status": "Approved", "verification_method": "id_lookup", "issuing_state": "NGA",
                         "id_lookup": {"outcome": "match"}}
        self.decision = {**self.session, "session_kind": "user", "session_url": self.session["url"], "status": "Approved",
                         "id_verifications": [self.identity], "liveness_checks": [{"status": "Approved"}]}
        self.split = {"amount": 100, "cycle": "kyc-test"}

    def fund_and_set_rule(self):
        self.post("/api/pay-in", {"amount": 100})
        self.post("/api/rules", {"type": "savings", "name": "Reserve", "value": 10})

    def test_incomplete_provider_setup_never_inherits_an_older_approval(self):
        self.settings = self.local
        self.post("/api/kyc/demo-verify", expected=200)
        with connect(self.settings.database) as db:
            db.execute("INSERT INTO kyc_requests VALUES (?, 'legacy', 'legacy-event', 1)", (self.uid,))
        self.fund_and_set_rule()
        for config in [dict(ninja_configured=True), dict(didit_key="partial"), dict(didit_workflow="partial"),
                       dict(dojah_widget="old-widget"), dict(supabase_url="https://example.test"),
                       dict(paystack_key="test"), {}]:
            with self.subTest(config=config):
                self.settings = replace(self.local, **config)
                result = self.state()
                self.assertFalse(result["kyc"])
                self.assertNotEqual(result["features"]["kyc"], "demo")
                self.assertEqual(result["verification"]["status"], "setup_required")
                self.post("/api/kyc/demo-verify", expected=403)
                self.post("/api/kyc/start", expected=503)
                self.post("/api/split", self.split, 403)
                self.assertEqual(self.state()["balance"], 100)

    def test_setup_message_names_the_missing_didit_environment_variable(self):
        for config, expected in [
            ({"didit_key": "partial"}, "DIDIT_SANDBOX_WORKFLOW_ID"),
            ({"didit_workflow": "partial"}, "DIDIT_SANDBOX_API_KEY"),
        ]:
            with self.subTest(config=config):
                self.settings = replace(self.local, **config)
                message = self.state()["verification"]["message"]
                self.assertIn(expected, message)

    @patch("backend.app.integrations.didit.request_json")
    def test_hosted_session_and_decision_gate_a_funded_split(self, remote):
        self.fund_and_set_rule()
        self.post("/api/kyc/demo-verify", expected=403)
        self.post("/api/split", self.split, 403)
        remote.assert_not_called()
        remote.return_value = self.session
        start = self.post("/api/kyc/start", {"vendor_data": "ignored", "sandbox_scenario": "ignored"}, 200)
        self.assertEqual((start["mode"], start["status"], start["url"]), ("didit", "pending", self.session["url"]))
        remote.assert_called_once_with(SESSIONS, {"x-api-key": "sandbox-test-key"},
                                       {"workflow_id": "ng-flow", "vendor_data": self.uid, "sandbox_scenario": "approve"})
        self.assertNotIn(self.settings.didit_key, str(start))
        remote.return_value = {**self.decision, "status": "In Progress", "liveness_checks": None}
        self.assertEqual(self.post("/api/kyc/start", expected=200)["url"], self.session["url"])
        remote.assert_called_with(SESSIONS + "first/decision/", {"x-api-key": "sandbox-test-key"}, None)
        partial = self.post("/api/kyc/refresh", {"kyc": True, "livenessPassed": True}, 200)
        self.assertTrue(partial["identityPassed"])
        self.assertFalse(partial["livenessPassed"])
        self.assertEqual(partial["url"], self.session["url"])
        self.assertEqual(self.state()["verification"]["url"], self.session["url"])
        remote.return_value = {**{key: value for key, value in self.decision.items() if key != "session_url"},
                               "status": "In Progress", "liveness_checks": None}
        resumed = self.post("/api/kyc/refresh", expected=200)
        self.assertEqual((resumed["status"], resumed["url"]), ("pending", self.session["url"]))
        self.post("/api/split", self.split, 403)
        self.assertEqual(self.state()["balance"], 100)
        remote.return_value = self.decision
        for _ in range(2):
            self.assertTrue(self.post("/api/kyc/refresh", expected=200)["kyc"])
        self.assertEqual([notice["title"] for notice in self.call("GET", "/api/notifications")[1]], ["Verification approved"])
        self.assertEqual(self.post("/api/split", self.split)["balance"], 90)
        self.post("/api/split", self.split, 409)
        # A provider revision after approval applies before another debit, even without a browser refresh.
        remote.return_value = {**self.decision, "status": "Declined"}
        self.post("/api/split", {"amount": 90, "cycle": "next"}, 403)
        self.assertFalse(self.state()["kyc"])
        self.assertEqual(self.state()["balance"], 90)

    @patch("backend.app.integrations.didit.request_json")
    def test_each_check_is_required_even_when_the_session_says_approved(self, remote):
        self.fund_and_set_rule()
        remote.return_value = self.session
        self.post("/api/kyc/start", expected=200)
        for change, expected in [
            ({"id_verifications": []}, "incomplete"),
            ({"id_verifications": [{**self.identity, "verification_method": "document"}]}, "incomplete"),
            ({"id_verifications": [{**self.identity, "issuing_state": "USA"}]}, "incomplete"),
            ({"id_verifications": [{**self.identity, "status": "Declined"}]}, "incomplete"),
            ({"id_verifications": [{**self.identity, "id_lookup": {"outcome": "partial_match"}}]}, "incomplete"),
            ({"liveness_checks": []}, "incomplete"),
            ({"liveness_checks": [{"status": "Declined"}]}, "incomplete"),
            ({"status": "In Review"}, "pending"), ({"status": "Expired"}, "declined"),
        ]:
            with self.subTest(change=change):
                remote.return_value = {**self.decision, **change}
                check = self.post("/api/kyc/refresh", expected=200)
                self.assertEqual(check["status"], expected)
                self.assertFalse(check["kyc"])
                self.post("/api/split", self.split, 403)
        self.assertEqual(self.state()["balance"], 100)

    @patch("backend.app.integrations.didit.request_json")
    def test_owner_workflow_reference_and_provider_errors(self, remote):
        self.fund_and_set_rule()
        for change in [dict(url="https://example.test/session"), dict(vendor_data="other"), dict(workflow_id="other"),
                       dict(session_kind="business")]:
            remote.return_value = {**self.session, **change}
            self.post("/api/kyc/start", expected=502)
            self.assertEqual(self.state()["verification"]["status"], "not_started")
        remote.return_value = self.session
        self.post("/api/kyc/start", expected=200)
        for field in ("session_kind", "session_id", "workflow_id", "vendor_data"):
            remote.return_value = {**self.decision, field: "other"}
            self.post("/api/kyc/refresh", expected=502)
            self.assertFalse(self.state()["kyc"])
        # A provider outage after a previous pass must also stop a new split.
        remote.return_value = self.decision
        self.post("/api/kyc/refresh", expected=200)
        for upstream, expected in [(401, 503), (429, 429)]:
            remote.side_effect = ProviderRejection(upstream, {"detail": "private"})
            result = self.post("/api/split", self.split, expected)
            self.assertNotIn("private", result["error"])
        remote.side_effect = AppError(502, "The provider is unavailable. Try again later.")
        self.post("/api/split", self.split, 502)
        self.assertEqual(self.state()["balance"], 100)
        self.register("other@example.test")
        remote.reset_mock()
        check = self.post("/api/kyc/refresh", {"session_id": "first", "vendor_data": self.uid}, 200)
        self.assertEqual(check["status"], "not_started")
        remote.assert_not_called()
        self.token = ""
        self.post("/api/kyc/refresh", expected=401)

    @patch("backend.app.integrations.didit.request_json")
    def test_delayed_refresh_cannot_approve_a_replacement_session(self, remote):
        remote.return_value = self.session
        self.post("/api/kyc/start", expected=200)

        def delayed_response(*args):
            # Another request finishes and replaces the first session during the original network call.
            remote.side_effect = None
            remote.return_value = {**self.decision, "status": "Declined"}
            self.post("/api/kyc/refresh", expected=200)
            remote.return_value = {**self.session, "session_id": "second", "url": "https://verify.didit.me/session/second"}
            self.post("/api/kyc/start", expected=200)
            return self.decision

        remote.side_effect = delayed_response
        self.post("/api/kyc/refresh", expected=409)
        self.assertEqual(self.state()["verification"]["status"], "pending")
        self.assertFalse(self.state()["kyc"])
