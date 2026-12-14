import hashlib
import hmac
import json
import time
from dataclasses import replace
from unittest.mock import patch

from backend.app.database import connect
from backend.app.integrations import email as email_delivery, hepaid
from backend.app.integrations.http_client import ProviderRejection
from backend.app.main import dispatch
from backend.tests.support import ApiCase


class HePaidTests(ApiCase):
    def hepaid_settings(self, **changes):
        return replace(self.settings, hepaid_key="hp_test_sk_fixture", **changes)

    @patch("backend.app.integrations.hepaid.request_json")
    def test_hepaid_checkout_rejects_amounts_below_twenty_naira(self, remote):
        self.register()
        self.settings = self.hepaid_settings(configured_payment_provider="hepaid")

        status, result = self.call("POST", "/api/payments/checkout", {"amount": 19.99})
        self.assertEqual(status, 400)
        self.assertIn("₦20.00", result["error"])
        remote.assert_not_called()
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM checkout_intents").fetchone()[0], 0)

    @patch("backend.app.integrations.hepaid.request_json")
    def test_hepaid_checkout_accepts_the_twenty_naira_minimum(self, remote):
        self.register()
        self.settings = self.hepaid_settings(configured_payment_provider="hepaid")

        def checkout(url, headers, payload):
            self.assertEqual(payload["amount"], 2_000)
            return {"success": True, "data": {
                "reference": payload["reference"], "status": "Pending",
                "checkoutUrl": "https://hepaid-checkout-dev.example.run.app/pay/checkout_1",
            }}

        remote.side_effect = checkout
        result = self.post("/api/payments/checkout", {"amount": 20})
        self.assertEqual(result["url"], "https://hepaid-checkout-dev.example.run.app/pay/checkout_1")

    @patch("backend.app.integrations.hepaid.request_json")
    def test_hepaid_checkout_and_verification_keep_the_existing_api(self, remote):
        self.register()
        self.settings = self.hepaid_settings(configured_payment_provider="hepaid")

        def checkout(url, headers, payload):
            self.assertTrue(url.endswith("/v1/transactions"))
            self.assertEqual(headers["Authorization"], "Bearer hp_test_sk_fixture")
            self.assertTrue(headers["Idempotency-Key"].startswith("paysplit-checkout-"))
            self.assertEqual(payload["amount"], 2500)
            self.assertEqual(payload["currency"], "NGN")
            return {"success": True, "data": {
                "reference": payload["reference"], "status": "Pending",
                "checkoutUrl": "https://hepaid-checkout-dev.example.run.app/pay/checkout_1",
            }}

        remote.side_effect = checkout
        result = self.post("/api/payments/checkout", {"amount": 25})
        self.assertEqual(result["url"], "https://hepaid-checkout-dev.example.run.app/pay/checkout_1")
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT provider FROM checkout_intents").fetchone()[0], "hepaid")

        def verify(url, headers, payload):
            self.assertTrue(url.endswith("/v1/transactions/" + result["reference"] + "/verify"))
            self.assertTrue(headers["Idempotency-Key"].startswith("paysplit-verify-"))
            self.assertEqual(payload, {})
            return {"success": True, "data": {
                "reference": result["reference"], "status": "Succeeded", "currency": "NGN",
                "amountPaid": 2500, "customer": {"email": "tester@example.test"},
            }}

        remote.side_effect = verify
        self.settings = self.hepaid_settings(configured_payment_provider="paystack")
        confirmed = self.post("/api/payments/confirm", {"reference": result["reference"]}, 201)
        self.assertEqual(confirmed["balance"], 25)

    @patch("backend.app.services.payout_service.receive")
    def test_non_payout_hepaid_webhooks_are_acknowledged_without_reconciliation(self, receive):
        self.settings = self.hepaid_settings(hepaid_webhook_secret="whsec_fixture")
        for event_type in ("payment.failed", "customer.updated"):
            raw = json.dumps({
                "id": "event_" + event_type, "type": event_type, "mode": "Test",
                "data": {"reference": "ps-payout-unrelated"},
            }).encode()
            timestamp = str(int(time.time()))
            signature = hmac.new(b"whsec_fixture", f"{timestamp}.".encode() + raw, hashlib.sha256).hexdigest()
            status, body = dispatch(self.settings, "POST", "/api/hepaid/webhook",
                                    {"HePaid-Signature": f"t={timestamp},v1={signature}"}, raw)
            self.assertEqual((status, body), (200, {"ok": True}))
        receive.assert_not_called()

    @patch("backend.app.integrations.hepaid.request_json")
    def test_signed_virtual_account_webhook_records_a_hepaid_salary(self, remote):
        uid = self.register()
        self.settings = self.hepaid_settings(configured_payment_provider="hepaid", configured_salary_provider="hepaid",
                                             hepaid_webhook_secret="whsec_fixture",
                                             hepaid_identity_number="22222222222")
        self.call("PATCH", "/api/profile", {"firstName": "Test", "lastName": "Member", "country": "NG",
                                            "phone": "08012345678"})
        self.post("/api/kyc/demo-verify", expected=200)
        virtual_account = {
            "id": "va_fixture", "status": "Active", "currency": "NGN",
            "customer": {"id": "customer_fixture", "email": "tester@example.test", "externalId": uid},
            "accounts": [{"accountNumber": "1234567890", "accountName": "Test Member", "bankName": "Test Bank"}],
        }
        salary_transaction = {
            "reference": "VA-TRANSFER-1", "source": "VirtualAccount", "status": "Succeeded", "currency": "NGN",
            "amountPaid": 100_000, "virtualAccountId": "va_fixture", "fee": 0,
            "paidAt": "2026-12-14T10:00:00+00:00",
        }

        def provider(url, headers, payload):
            if url.endswith("/v1/virtual-accounts"):
                self.assertEqual(payload["identity"], {"type": "Bvn", "number": "22222222222"})
                return {"success": True, "data": virtual_account}
            self.assertTrue(url.endswith("/v1/transactions/VA-TRANSFER-1"))
            return {"success": True, "data": salary_transaction}

        remote.side_effect = provider
        account = self.post("/api/salary/account")
        self.assertEqual((account["provider"], account["accountNumber"]), ("hepaid", "1234567890"))

        raw = json.dumps({
            "id": "event_1", "type": "virtual_account.credited", "createdAt": "2026-12-14T10:00:01+00:00",
            "mode": "Test", "data": {"transaction": salary_transaction, "virtualAccount": virtual_account},
        }).encode()
        timestamp = str(int(time.time()))
        signature = hmac.new(b"whsec_fixture", f"{timestamp}.".encode() + raw, hashlib.sha256).hexdigest()
        status, body = dispatch(self.settings, "POST", "/api/hepaid/webhook",
                                {"HePaid-Signature": f"t={timestamp},v1={signature}"}, raw)
        self.assertEqual((status, body), (200, {"ok": True}))
        state = self.state()
        self.assertEqual(state["salary"]["provider"], "hepaid")
        self.assertEqual(state["salary"]["payments"][0]["provider"], "hepaid")
        self.assertEqual(state["balance"], 1000)

    @patch("backend.app.integrations.hepaid.request_json")
    def test_hepaid_salary_can_be_reconciled_without_a_webhook_secret(self, remote):
        uid = self.register()
        self.settings = self.hepaid_settings(configured_payment_provider="hepaid", configured_salary_provider="hepaid",
                                             hepaid_identity_number="22222222222")
        self.call("PATCH", "/api/profile", {"firstName": "Test", "lastName": "Member", "country": "NG",
                                            "phone": "08012345678"})
        self.post("/api/kyc/demo-verify", expected=200)
        virtual_account = {
            "id": "va_fixture", "status": "Active", "currency": "NGN",
            "customer": {"id": "customer_fixture", "email": "tester@example.test", "externalId": uid},
            "accounts": [{"accountNumber": "1234567890", "accountName": "Test Member", "bankName": "Test Bank"}],
        }
        credits = [
            {
                "reference": "VA-TRANSFER-1", "source": "VirtualAccount", "status": "Succeeded",
                "currency": "NGN", "amountPaid": 100_000, "virtualAccountId": "va_fixture", "fee": 0,
                "paidAt": "2026-12-14T10:00:00+00:00",
            },
            {
                "reference": "VA-TRANSFER-PENDING", "source": "VirtualAccount", "status": "Pending",
                "currency": "NGN", "amountPaid": 0, "virtualAccountId": "va_fixture", "fee": 0,
                "paidAt": None,
            },
        ]

        def provider(url, headers, payload):
            if url.endswith("/v1/virtual-accounts"):
                return {"success": True, "data": virtual_account}
            self.assertIn("/virtual-accounts/paysplit-salary-" + uid + "/transactions?", url)
            self.assertIn("page=1", url)
            self.assertIn("pageSize=100", url)
            return {"success": True, "data": {"items": credits, "page": 1, "pageSize": 100, "totalCount": 2}}

        remote.side_effect = provider
        self.post("/api/salary/account")
        result = self.post("/api/salary/sync", {}, expected=200)
        self.assertEqual(result["checked"], 2)
        self.assertEqual(result["recordedCount"], 1)
        self.assertEqual(result["recorded"][0]["reference"], "VA-TRANSFER-1")
        state = self.state()
        self.assertEqual(state["balance"], 1000)
        self.assertEqual(state["salary"]["payments"][0]["provider"], "hepaid")

        repeated = self.post("/api/salary/sync", {}, expected=200)
        self.assertEqual(repeated["recordedCount"], 0)
        self.assertEqual(self.state()["balance"], 1000)

    @patch("backend.app.integrations.hepaid.request_json")
    def test_hepaid_transfer_uses_full_bank_details_and_normalizes_status(self, remote):
        payout = {"transaction_id": "t1", "reference": "ps-payout-t1", "amount_minor": 20_000,
                  "bank_code": "058", "account_number": "0123456789", "account_name": "ADA OBI",
                  "narration": "Salary allocation"}

        def transfer(url, headers, payload):
            self.assertTrue(url.endswith("/v1/transfers"))
            self.assertEqual(payload["recipient"], {
                "bankCode": "058", "accountNumber": "0123456789", "accountName": "ADA OBI",
            })
            self.assertEqual(headers["Idempotency-Key"], "paysplit-payout-ps-payout-t1")
            return {"success": True, "data": {
                "reference": "ps-payout-t1", "status": "Succeeded", "currency": "NGN", "amount": 20_000,
                "recipient": payload["recipient"],
            }}

        remote.side_effect = transfer
        self.assertEqual(hepaid.initiate_transfer(self.hepaid_settings(), payout), "succeeded")

    @patch("backend.app.integrations.hepaid.request_json")
    def test_hepaid_payout_runs_through_the_existing_split_queue(self, remote):
        self.register()
        self.settings = replace(self.settings, hepaid_key="hp_test_sk_fixture",
                                configured_payment_provider="demo", configured_payout_provider="hepaid")
        self.post("/api/kyc/demo-verify", expected=200)
        self.post("/api/pay-in", {"amount": 1000})
        sent = False

        def provider(url, headers, payload):
            nonlocal sent
            if "/banks/resolve" in url:
                self.assertIn("accountNumber=0123456789", url)
                return {"success": True, "data": {
                    "bankCode": "058", "bankName": "Test Bank", "accountNumber": "0123456789",
                    "accountName": "Test Beneficiary",
                }}
            if url.endswith("/v1/transfers"):
                self.assertEqual(payload["recipient"]["accountNumber"], "0123456789")
                sent = True
                return {"success": True, "data": {
                    "reference": payload["reference"], "status": "Succeeded", "currency": "NGN",
                    "amount": payload["amount"], "recipient": payload["recipient"],
                }}
            if not sent:
                raise ProviderRejection(404, {})
            return {"success": True, "data": {
                "reference": url.rsplit("/", 1)[-1], "status": "Succeeded", "currency": "NGN",
                "amount": 20_000, "recipient": {"accountNumber": "0123456789"},
            }}

        remote.side_effect = provider
        beneficiary = self.post("/api/beneficiaries", {
            "name": "Test Beneficiary", "bankCode": "058", "account": "0123456789",
            "accountNameConfirmed": "Test Beneficiary",
        })
        self.assertTrue(beneficiary["payoutLinked"])
        self.post("/api/rules", {"beneficiaryId": beneficiary["id"], "type": "fixed", "value": 200})
        split = self.post("/api/split", {"amount": 1000, "cycle": "hepaid-payout"})
        self.assertEqual((split["status"], split["balance"]), ("completed", 800))
        self.assertTrue(sent)


class SmtpTests(ApiCase):
    @patch("backend.app.integrations.smtp.smtplib.SMTP_SSL")
    def test_zeptomail_smtp_is_used_for_receipts_when_configured(self, smtp_ssl):
        settings = self.settings = replace(
            self.settings, smtp_host="smtp.zeptomail.com", smtp_port=465, smtp_username="emailapikey",
            smtp_password="fixture", email_from="PaySplit <no-reply@talentnation.ai>",
        )
        body = "Body\nOpen https://pay.example.test/pages/login.html?next=1&ref=email"
        result = email_delivery.send_email(settings, "tester@example.test", "Receipt", body, "stable-key")
        self.assertTrue(result["id"].startswith("<"))
        smtp_ssl.assert_called_once()
        server = smtp_ssl.return_value
        server.login.assert_called_once_with("emailapikey", "fixture")
        message = server.send_message.call_args.args[0]
        self.assertEqual(message["To"], "tester@example.test")
        self.assertEqual(message["Subject"], "Receipt")
        plain = message.get_body(preferencelist=("plain",))
        rich = message.get_body(preferencelist=("html",))
        self.assertIn("Body", plain.get_content())
        self.assertIn("https://pay.example.test/pages/login.html?next=1&ref=email", plain.get_content())
        self.assertIn('href="https://pay.example.test/pages/login.html?next=1&amp;ref=email"', rich.get_content())

