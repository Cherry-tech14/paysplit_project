import hashlib
import hmac
import json
from dataclasses import replace
from unittest.mock import Mock, patch

from backend.app.database import connect
from backend.app.integrations.http_client import ProviderRejection
from backend.app.main import dispatch
from backend.app.tasks.scheduled_splits import run_periodically
from backend.app.validation import AppError
from backend.tests.support import ApiCase


class PayoutTests(ApiCase):
    def setUp(self):
        super().setUp()
        self.register()
        self.post("/api/pay-in", {"amount": 1000})
        self.settings = replace(self.settings, paystack_key="sk_test_payout_fixture")

    def link_and_add_rules(self, remote):
        def recipient(url, _headers, request):
            self.assertTrue(url.endswith("/transferrecipient"))
            self.assertEqual(request["type"], "nuban")
            return {"status": True, "data": {
                "domain": "test", "currency": "NGN", "active": True, "recipient_code": "RCP_fixture",
                "details": {"account_number": request["account_number"], "bank_code": request["bank_code"],
                            "bank_name": "Test Bank"},
            }}

        remote.side_effect = recipient
        beneficiary = self.post("/api/beneficiaries", {"name": "Test Beneficiary", "bankCode": "058", "account": "0000000000"})
        self.assertTrue(beneficiary["payoutLinked"])
        self.assertEqual(beneficiary["account"], "••••••0000")
        self.assertNotIn("RCP_fixture", str(beneficiary))
        self.post("/api/rules", {"beneficiaryId": beneficiary["id"], "type": "fixed", "value": 200})
        self.post("/api/rules", {"name": "Reserve", "type": "savings", "value": 100})

    def send_event(self, reference, event="transfer.reversed", *, signed=True):
        raw = json.dumps({"event": event, "data": {"domain": "test", "reference": reference}}).encode()
        signature = hmac.new(self.settings.paystack_key.encode(), raw, hashlib.sha512).hexdigest() if signed else "invalid"
        return dispatch(self.settings, "POST", "/api/payments/webhook", {"X-Paystack-Signature": signature}, raw)

    @patch("backend.app.services.kyc_service.verified", return_value=True)
    @patch("backend.app.integrations.paystack.request_json")
    def test_payout_timeout_reconciles_and_reversal_returns_collection_funds_once(self, remote, _verified):
        self.link_and_add_rules(remote)
        transfer = {}
        submissions = []
        transfer_visible = True

        def provider(url, _headers, request):
            if url.endswith("/transfer"):
                submissions.append(request)
                self.assertEqual(request["amount"], 20_000)
                self.assertEqual(request["recipient"], "RCP_fixture")
                transfer.update(domain="test", currency="NGN", reference=request["reference"], amount=request["amount"],
                                status="success", recipient={"recipient_code": request["recipient"]})
                raise AppError(502, "The provider is unavailable. Try again later.")
            if not transfer or not transfer_visible:
                raise ProviderRejection(404, {"message": "Transfer not found"})
            self.assertTrue(url.endswith("/verify/" + transfer["reference"]))
            return {"status": True, "data": transfer}

        remote.side_effect = provider
        split = self.post("/api/split", {"amount": 1000, "cycle": "sandbox-payout"})
        self.assertEqual((split["status"], split["balance"]), ("pending", 700))
        _verified.return_value = False
        transfer_visible = False
        self.assertEqual(self.post("/api/payouts/refresh", expected=200)["pending"], 1)
        self.assertEqual(len(submissions), 1)
        transfer_visible = True
        self.assertEqual(self.post("/api/payouts/refresh", expected=200)["completed"], 1)
        self.assertEqual(self.state()["balance"], 700)
        self.assertEqual(len(submissions), 1)

        with self.assertRaises(AppError) as error:
            self.send_event(transfer["reference"], signed=False)
        self.assertEqual(error.exception.status, 403)
        transfer["status"] = "reversed"
        for _ in range(2):
            self.assertEqual(self.send_event(transfer["reference"]), (200, {"ok": True}))
        state = self.state()
        self.assertEqual((state["balance"], state["wallet"]["savings"]), (900, 100))
        self.assertEqual(sum(row["type"] == "refund" for row in state["transactions"]), 1)
        receipt = self.call("GET", "/api/receipts/" + split["splitId"])[1]
        self.assertEqual(receipt["split"]["status"], "partial")
        self.assertEqual([item["status"] for item in receipt["allocations"]], ["reversed", "completed"])
        self.assertEqual(len(submissions), 1)

    @patch("backend.app.services.kyc_service.verified", return_value=True)
    @patch("backend.app.integrations.paystack.request_json")
    def test_definitive_first_rejection_returns_reserved_funds_once(self, remote, _verified):
        self.link_and_add_rules(remote)
        submissions = []

        def provider(url, _headers, request):
            if url.endswith("/transfer"):
                submissions.append(request["reference"])
                raise ProviderRejection(400, {"message": "Invalid recipient"})
            raise ProviderRejection(404, {"message": "Transfer not found"})

        remote.side_effect = provider
        result = self.post("/api/split", {"amount": 1000, "cycle": "recipient-rejected"})
        self.assertEqual((result["status"], result["balance"]), ("partial", 900))
        self.post("/api/payouts/refresh", expected=200)
        self.assertEqual(len(submissions), 1)
        self.assertEqual(sum(row["type"] == "refund" for row in self.state()["transactions"]), 1)
        notices = self.call("GET", "/api/notifications")[1]
        self.assertCountEqual([notice["title"] for notice in notices], ["Transfer failed", "Salary split partially completed"])

    @patch("backend.app.services.kyc_service.verified", return_value=True)
    @patch("backend.app.integrations.paystack.request_json")
    def test_rejection_after_an_ambiguous_attempt_waits_for_reconciliation(self, remote, _verified):
        self.link_and_add_rules(remote)
        submissions = []
        settled = {}

        def provider(url, _headers, request):
            if url.endswith("/transfer"):
                submissions.append(request["reference"])
                if len(submissions) == 1:
                    raise AppError(502, "The provider is unavailable.")
                raise ProviderRejection(400, {"message": "Invalid recipient"})
            if settled:
                return {"status": True, "data": settled}
            raise ProviderRejection(404, {"message": "Transfer not found"})

        remote.side_effect = provider
        result = self.post("/api/split", {"amount": 1000, "cycle": "ambiguous-payout"})
        self.assertEqual(result["status"], "pending")
        self.assertEqual(self.post("/api/payouts/refresh", expected=200)["pending"], 1)
        self.assertEqual(submissions, [submissions[0]] * 2)
        self.assertEqual(self.state()["balance"], 700)
        settled.update(domain="test", currency="NGN", status="success", amount=20000, reference=submissions[0],
                       recipient={"recipient_code": "RCP_fixture"})
        self.assertEqual(self.post("/api/payouts/refresh", expected=200)["completed"], 1)
        self.assertEqual(self.state()["balance"], 700)

    @patch("backend.app.services.kyc_service.verified", return_value=True)
    @patch("backend.app.integrations.paystack.request_json")
    def test_provider_mismatch_keeps_the_allocation_pending_until_verified_failure(self, remote, _verified):
        self.link_and_add_rules(remote)
        transfer = {}

        def provider(url, _headers, request):
            if url.endswith("/transfer"):
                transfer.update(domain="test", currency="NGN", reference=request["reference"], amount=request["amount"],
                                status="failed", recipient={"recipient_code": "RCP_wrong"})
                return {"status": True, "data": {**transfer, "status": "pending"}}
            if not transfer:
                raise ProviderRejection(404, {"message": "Transfer not found"})
            return {"status": True, "data": transfer}

        remote.side_effect = provider
        split = self.post("/api/split", {"amount": 1000})
        self.assertEqual((split["status"], split["balance"]), ("pending", 700))
        transfer["recipient"] = {"recipient_code": "RCP_fixture"}
        self.assertEqual(self.post("/api/payouts/refresh", expected=200)["failed"], 1)
        self.assertEqual(self.state()["balance"], 900)

    @patch("backend.app.integrations.paystack.request_json")
    def test_link_requires_the_saved_account_and_owner(self, remote):
        item = self.post("/api/beneficiaries", {"name": "Existing", "bank": "Test Bank", "account": "0000000000"})
        request = {"beneficiaryId": item["id"], "account": "0000000001", "bankCode": "058"}
        self.post("/api/beneficiaries/link", request, 400)
        self.register("other@example.test")
        self.post("/api/beneficiaries/link", {**request, "account": "0000000000"}, 404)
        remote.assert_not_called()
        with connect(self.settings.database) as db:
            self.assertIsNone(db.execute("SELECT paystack_recipient_code FROM beneficiaries").fetchone()[0])

    @patch("backend.app.integrations.paystack.request_json")
    def test_checkout_webhook_verifies_the_payment_and_queues_salary_once(self, remote):
        remote.side_effect = lambda _url, _headers, data: {
            "status": True, "data": {"authorization_url": "https://checkout.paystack.com/test",
                                     "reference": data["reference"]}
        }
        checkout = self.post("/api/payments/checkout", {"amount": 50, "autoSplit": True})
        reference = checkout["reference"]
        remote.side_effect = None
        payment = {"status": "success", "reference": reference, "currency": "NGN",
                   "amount": 1_000, "customer": {"email": "tester@example.test"}}
        remote.return_value = {"status": True, "data": payment}
        with self.assertRaises(AppError) as error:
            self.send_event(reference, "charge.success")
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(self.state()["balance"], 1000)

        payment["amount"] = 5_000
        for _ in range(2):
            self.assertEqual(self.send_event(reference, "charge.success"), (200, {"ok": True}))
        state = self.state()
        self.assertEqual(state["balance"], 1050)
        self.assertEqual(state["upcomingSplit"]["amount"], 50)
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM salary_split_jobs").fetchone()[0], 1)
        self.post("/api/rules", {"type": "savings", "name": "Reserve", "value": 10})
        with patch("backend.app.services.kyc_service.verified", return_value=True):
            stop = Mock()
            stop.is_set.side_effect = [False, False, True]
            run_periodically(self.settings, stop)
        state = self.state()
        self.assertEqual((state["balance"], state["wallet"]["savings"]), (1040, 10))
        self.assertEqual(sum(row["type"] == "split" for row in state["transactions"]), 1)
