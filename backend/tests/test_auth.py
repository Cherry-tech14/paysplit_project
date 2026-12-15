import hashlib
import hmac
import json
import os
import re
import smtplib
from dataclasses import replace
from io import BytesIO
from urllib.parse import urlencode
from unittest.mock import patch
from urllib.error import HTTPError

from backend.app.database import connect
from backend.app.integrations import email as email_delivery
from backend.app.integrations.http_client import ProviderRejection
from backend.app.main import dispatch
from backend.app.models.user import SESSION_LIFETIME
from backend.app.validation import AppError
from backend.tests.support import ApiCase


class AuthTests(ApiCase):
    @patch.dict(os.environ, {"SMTP_PASSWORD": "fixture"}, clear=True)
    def test_zeptomail_defaults_require_only_the_smtp_password(self):
        settings = self.settings.__class__.from_env()
        self.assertEqual(settings.auth_provider, "local")
        self.assertEqual(settings.smtp_host, "smtp.zeptomail.com")
        self.assertEqual(settings.smtp_username, "emailapikey")
        self.assertEqual(settings.email_from, "PaySplit <no-reply@talentnation.ai>")
        self.assertTrue(email_delivery.configured(settings))

    def test_health_reports_whether_kyc_is_configured(self):
        self.settings = replace(self.settings, didit_key="fixture")
        result = self.call("GET", "/api/health")[1]
        self.assertEqual((result["kycProvider"], result["kycConfigured"]), ("didit", False))
        self.settings = replace(self.settings, didit_workflow="workflow-fixture")
        result = self.call("GET", "/api/health")[1]
        self.assertEqual((result["kycProvider"], result["kycConfigured"]), ("didit", True))

    @patch("backend.app.integrations.smtp.smtplib.SMTP_SSL")
    def test_failed_confirmation_email_rolls_back_and_can_be_retried(self, smtp_ssl):
        self.settings = replace(
            self.settings, legacy_demo=False, supabase_url="https://hosted.example.test",
            supabase_key="hosted-key", smtp_password="fixture", public_url="https://pay.example.test",
        )
        fields = {
            "firstName": "Test", "lastName": "Member", "email": "retry@example.test",
            "password": "test-password-123", "confirmPassword": "test-password-123",
        }
        server = smtp_ssl.return_value
        server.login.side_effect = smtplib.SMTPAuthenticationError(535, b"invalid credentials")
        result = self.post("/api/register", fields, 502)
        self.assertEqual(result["code"], "smtp_auth_failed")
        self.assertIn("SMTP_USERNAME", result["error"])
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)

        server.login.side_effect = None
        self.assertEqual(self.post("/api/register", fields, 200), {"confirmationRequired": True})
        self.assertTrue(server.send_message.called)
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users WHERE email = ?", (fields["email"],)).fetchone()[0], 1)

    def test_registration_falls_back_to_zeptomail_https_when_smtp_is_blocked(self):
        self.settings = replace(
            self.settings, legacy_demo=False, smtp_password="fixture",
            email_from="PaySplit <no-reply@talentnation.ai>", public_url="https://pay.example.test",
        )
        fields = {
            "firstName": "Test", "lastName": "Member", "email": "https@example.test",
            "password": "test-password-123", "confirmPassword": "test-password-123",
        }
        with patch("backend.app.integrations.smtp.smtplib.SMTP_SSL") as smtp_ssl, \
                patch("backend.app.integrations.zeptomail.request_json") as request_json:
            smtp_ssl.side_effect = ConnectionRefusedError("outbound SMTP is blocked")
            request_json.return_value = {"request_id": "zeptomail-request-1"}
            self.assertEqual(self.post("/api/register", fields, 200), {"confirmationRequired": True})

        url, headers, payload = request_json.call_args.args
        self.assertEqual(url, "https://api.zeptomail.com/v1.1/email")
        self.assertEqual(headers, {"Authorization": "Zoho-enczapikey fixture"})
        self.assertEqual(payload["from"], {"address": "no-reply@talentnation.ai", "name": "PaySplit"})
        self.assertEqual(payload["to"], [{"email_address": {"address": fields["email"], "name": ""}}])
        link = re.search(r"https://pay\.example\.test/pages/login\.html#verify-email=([A-Za-z0-9_-]+)",
                         payload["textbody"])
        self.assertIsNotNone(link)
        self.assertIn('href="' + link.group(0) + '"', payload["htmlbody"])

    def test_render_uses_zeptomail_https_without_waiting_for_smtp(self):
        self.settings = replace(
            self.settings, legacy_demo=False, supabase_url="https://hosted.example.test", supabase_key="hosted-key",
            smtp_password="fixture", email_from="PaySplit <no-reply@talentnation.ai>",
            public_url="https://pay.example.test", on_render=True,
        )
        fields = {
            "firstName": "Test", "lastName": "Member", "email": "render@example.test",
            "password": "test-password-123", "confirmPassword": "test-password-123",
        }
        with patch("backend.app.integrations.smtp.smtplib.SMTP_SSL") as smtp_ssl, \
                patch("backend.app.integrations.zeptomail.request_json") as request_json:
            request_json.return_value = {"request_id": "zeptomail-request-2"}
            self.assertEqual(self.post("/api/register", fields, 200), {"confirmationRequired": True})

        request_json.assert_called_once()
        smtp_ssl.assert_not_called()

    def test_zeptomail_https_failure_rolls_back_registration(self):
        self.settings = replace(
            self.settings, legacy_demo=False, smtp_password="fixture",
            email_from="PaySplit <no-reply@talentnation.ai>", public_url="https://pay.example.test",
        )
        fields = {
            "firstName": "Test", "lastName": "Member", "email": "https-fail@example.test",
            "password": "test-password-123", "confirmPassword": "test-password-123",
        }
        with patch("backend.app.integrations.smtp.smtplib.SMTP_SSL") as smtp_ssl, \
                patch("backend.app.integrations.zeptomail.request_json") as request_json:
            smtp_ssl.side_effect = ConnectionRefusedError("outbound SMTP is blocked")
            request_json.side_effect = AppError(502, "provider unavailable")
            result = self.post("/api/register", fields, 502)
        self.assertEqual(result["code"], "zeptomail_unreachable")
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)

    @patch("backend.app.integrations.smtp.smtplib.SMTP_SSL")
    def test_local_registration_sends_a_clickable_confirmation_link(self, smtp_ssl):
        self.settings = replace(
            self.settings, legacy_demo=False,
            supabase_url="https://hosted.example.test", supabase_key="hosted-key",
            smtp_host="smtp.zeptomail.com", smtp_port=465, smtp_security="ssl",
            smtp_username="emailapikey", smtp_password="fixture",
            email_from="PaySplit <no-reply@talentnation.ai>", public_url="https://pay.example.test",
        )
        self.assertEqual(self.settings.public_features()["auth"], "local")
        fields = {
            "firstName": "Test", "lastName": "Member", "email": "tester@example.test",
            "password": "test-password-123", "confirmPassword": "test-password-123",
        }
        self.assertEqual(self.post("/api/register", fields, 200), {"confirmationRequired": True})
        server = smtp_ssl.return_value
        message = server.send_message.call_args.args[0]
        plain = message.get_body(preferencelist=("plain",)).get_content()
        rich = message.get_body(preferencelist=("html",)).get_content()
        match = re.search(r"https://pay\.example\.test/pages/login\.html#verify-email=([A-Za-z0-9_-]+)", plain)
        self.assertIsNotNone(match)
        self.assertIn('href="' + match.group(0) + '"', rich)
        self.post("/api/confirm-email", {"token": match.group(1)}, 200)
        self.token = self.post("/api/login", {
            "email": fields["email"], "password": fields["password"],
        }, 200)["token"]
        self.assertEqual(self.state()["user"]["email"], fields["email"])

    def test_sessions_expire_and_signing_in_replaces_expired_access(self):
        with patch("backend.app.models.user.time.time", return_value=1_800_000_000) as clock:
            self.register()
            old_token = self.token
            clock.return_value += SESSION_LIFETIME - 1
            self.assertEqual(self.call("GET", "/api/me")[0], 200)
            clock.return_value += 1
            self.assertEqual(self.call("GET", "/api/me")[0], 401)
            self.token = self.post("/api/login", {"email": "tester@example.test", "password": "test-password-123"}, 200)["token"]
            self.assertNotEqual(self.token, old_token)
            self.assertEqual(self.call("GET", "/api/me")[0], 200)
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 1)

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
        self.settings = replace(self.settings, configured_auth_provider="supabase",
                                supabase_url="https://example.test", supabase_key="test")
        email = "tester@example.test"
        fields = {"email": email, "password": "test-password-123"}
        remote.return_value = {"id": "provider-subject", "email": email}
        self.assertEqual(self.post("/api/register", fields, 200), {"confirmationRequired": True})
        signup_url = remote.call_args.args[0]
        self.assertTrue(signup_url.startswith("https://example.test/auth/v1/signup?"))
        self.assertIn("redirect_to=", signup_url)
        self.assertIn("confirmed%3D1", signup_url)
        self.assertEqual(self.call("GET", "/api/me")[0], 401)
        remote.return_value = {}
        self.post("/api/register", fields, 502)
        remote.return_value = {"user": {"id": "provider-subject", "email": email}, "access_token": "verified-session"}
        first = self.post("/api/login", fields, 200)
        second = self.post("/api/login", fields, 200)
        self.assertEqual(first["user"], second["user"])
        self.assertNotEqual(first["token"], second["token"])

    @patch("backend.app.integrations.supabase.request_json")
    def test_supabase_registration_rejects_a_local_duplicate_before_the_provider_call(self, remote):
        uid = self.register()
        self.settings = replace(self.settings, configured_auth_provider="supabase",
                                supabase_url="https://example.test", supabase_key="test")
        result = self.post("/api/register", {
            "firstName": "Test", "lastName": "Member", "email": "TESTER@EXAMPLE.TEST",
            "password": "another-password-123", "confirmPassword": "another-password-123",
        }, 409)
        self.assertEqual(result["code"], "email_in_use")
        self.assertIn("already exists", result["error"])
        remote.assert_not_called()
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT id FROM users WHERE email = ?", ("tester@example.test",)).fetchone()[0], uid)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 1)

    @patch("backend.app.integrations.supabase.request_json")
    def test_supabase_registration_rejects_provider_duplicate_without_creating_an_account(self, remote):
        self.settings = replace(self.settings, configured_auth_provider="supabase",
                                supabase_url="https://example.test", supabase_key="test")
        fields = {
            "firstName": "Test", "lastName": "Member", "email": "tester@example.test",
            "password": "test-password-123", "confirmPassword": "test-password-123",
        }
        remote.side_effect = ProviderRejection(422, {"error_code": "user_already_exists"})
        result = self.post("/api/register", fields, 409)
        self.assertEqual(result["code"], "email_in_use")
        self.assertIn("already exists", result["error"])
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)

        remote.side_effect = None
        remote.return_value = {"id": "existing-subject", "email": "tester@example.test", "identities": []}
        result = self.post("/api/register", fields, 409)
        self.assertEqual(result["code"], "email_in_use")
        self.assertIn("already exists", result["error"])
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)

    @patch("backend.app.integrations.http_client.build_opener")
    def test_supabase_auth_and_delivery_errors_reach_the_client_safely(self, opener):
        self.settings = replace(self.settings, configured_auth_provider="supabase",
                                supabase_url="https://example.test", supabase_key="test")
        fields = {"email": "tester@example.test", "password": "test-password-123"}
        private_text = "private-provider-diagnostic"
        cases = [
            ("login", 400, {"error_code": "email_not_confirmed"}, 403, "email_not_confirmed", "Confirm your email"),
            ("login", 400, {"error": "invalid_grant", "error_description": "Email not confirmed"},
             403, "email_not_confirmed", "Confirm your email"),
            ("login", 400, {"code": "invalid_credentials"}, 401, "invalid_credentials", "Email or password"),
            ("register", 403, {"code": "email_address_not_authorized"}, 403, "email_address_not_authorized", "team"),
            ("resend-confirmation", 429, {"error_code": "over_email_send_rate_limit"},
             429, "over_email_send_rate_limit", "limit to reset"),
            ("login", 401, {"message": "Invalid API key"}, 503, "invalid_api_key", "API key"),
            ("register", 500, {"msg": private_text}, 502, None, "SMTP"),
            ("login", 400, {"msg": private_text}, 400, None, "Auth logs"),
        ]
        for path, upstream, body, status, code, hint in cases:
            with self.subTest(path=path, body=body):
                body = {**body, "hint": private_text}
                opener.return_value.open.side_effect = HTTPError(
                    "https://example.test", upstream, "Rejected", {}, BytesIO(json.dumps(body).encode())
                )
                result = self.post("/api/" + path, fields, status)
                self.assertEqual(result.get("code"), code)
                self.assertIn(hint, result["error"])
                self.assertNotIn(private_text, str(result))
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], 0)

    @patch("backend.app.integrations.supabase.request_json")
    def test_resend_uses_email_only_and_does_not_disclose_account_state(self, remote):
        fields = {"email": " Tester@Example.Test "}
        self.post("/api/resend-confirmation", fields, 400)
        self.settings = replace(self.settings, configured_auth_provider="supabase",
                                supabase_url="https://example.test", supabase_key="test",
                                public_url="https://pay.example.test")
        self.post("/api/resend-confirmation", {"email": "bad-address"}, 400)
        remote.assert_not_called()
        remote.return_value = {}
        self.assertEqual(self.post("/api/resend-confirmation", fields, 200), {"ok": True})
        redirect = urlencode({"redirect_to": "https://pay.example.test/pages/login.html?confirmed=1"})
        remote.assert_called_once_with("https://example.test/auth/v1/resend?" + redirect, {"apikey": "test"},
                                       {"type": "signup", "email": "tester@example.test"})
        for code in ("user_not_found", "email_already_confirmed"):
            remote.side_effect = ProviderRejection(422, {"error_code": code})
            self.assertEqual(self.post("/api/resend-confirmation", fields, 200), {"ok": True})
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM users").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], 0)

    def test_hosted_kyc_requires_authenticated_completion_for_this_widget(self):
        self.register()
        self.post("/api/kyc/demo-verify", expected=200)
        self.settings = replace(self.settings, dojah_key="private", dojah_public_key="public",
                                dojah_app_id="app", dojah_widget="widget", dojah_webhook_secret="subscription")
        self.assertFalse(self.state()["kyc"])
        self.post("/api/kyc/demo-verify", expected=403)
        options = self.post("/api/kyc/start", expected=200)
        event = {"metadata": options["metadata"], "reference_id": options["reference_id"],
                 "verification_status": "Completed", "widget_id": "widget"}
        self.post("/api/kyc/webhook", event, 403)
        self.assertFalse(self.state()["kyc"])

        def deliver(payload):
            raw = json.dumps(payload).encode()
            signature = hmac.new(b"subscription", raw, hashlib.sha256).hexdigest()
            return dispatch(self.settings, "POST", "/api/kyc/webhook", {"X-Dojah-Signature": signature}, raw)

        evidence = {"government_data": {"status": True, "data": {"bvn": {"entity": {"sc": True}}}},
                    "selfie": {"status": True}}
        deliver({**event, "verification_status": "Pending"})
        deliver({**event, "widget_id": "different-widget"})
        self.assertEqual(self.state()["verification"]["status"], "pending")
        deliver({**event, "status": True})
        self.assertEqual(self.state()["verification"]["status"], "incomplete")
        complete = {**event, "data": evidence, "status": True, "verification_mode": "LIVENESS"}
        for changes, result in [
            ({"data": {"government_data": evidence["government_data"]}}, "incomplete"),
            ({"data": {"selfie": evidence["selfie"]}}, "incomplete"),
            ({"verification_mode": "PHOTO"}, "incomplete"),
            ({"status": False}, "declined"),
            ({"verification_status": "Failed"}, "declined"),
        ]:
            retry = self.post("/api/kyc/start", expected=200)["reference_id"]
            deliver({**complete, **changes, "reference_id": retry})
            self.assertEqual(self.state()["verification"]["status"], result)
        reference = self.post("/api/kyc/start", expected=200)["reference_id"]
        self.assertNotEqual(reference, options["reference_id"])
        deliver(complete)  # An old reference cannot finish the replacement attempt.
        self.assertFalse(self.state()["kyc"])
        deliver({**complete, "reference_id": reference})
        deliver({**complete, "reference_id": reference})
        self.assertTrue(self.state()["kyc"])
