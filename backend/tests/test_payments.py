import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from backend.app.database import connect
from backend.tests.support import ApiCase


class PaymentTests(ApiCase):
    def setUp(self):
        super().setUp()
        self.register()

    def test_concurrent_retries_credit_once(self):
        data = {"amount": "12.35", "reference": "same-payment"}
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.call("POST", "/api/pay-in", data), range(4)))
        self.assertEqual(sorted(status for status, _ in results), [200, 200, 200, 201])
        self.assertEqual(self.state()["balance"], 12.35)
        self.post("/api/pay-in", {**data, "amount": 50}, 409)

    def test_invalid_amounts_are_rejected(self):
        for value in (0, -2, True, "NaN", "Infinity", "0.001", "100000001", {}, []):
            with self.subTest(value=value):
                self.post("/api/pay-in", {"amount": value}, 400)
        self.assertEqual(self.state()["transactions"], [])

    @patch("backend.app.integrations.http_client.build_opener")
    def test_rejected_checkout_gives_a_safe_reason_and_keeps_the_account_signed_in(self, opener):
        self.settings = replace(self.settings, paystack_key="sk_test_private")
        private_text = "sk_test_private payer@example.test"
        cases = [
            (401, {"message": "Invalid key " + private_text}, 503, "Test Secret Key"),
            (403, b"<html>Forbidden</html>", 503, "API restrictions"),
            (400, {"code": "currency_not_supported", "message": private_text}, 400, "NGN"),
            (422, {"message": "Invalid email: " + private_text}, 400, "customer email"),
            (400, {"message": "Invalid callback_url"}, 400, "PAYSTACK_CALLBACK_URL"),
            (400, {"message": "Amount below minimum"}, 400, "amount"),
            (429, {}, 429, "too many requests"),
            (400, {"message": private_text}, 400, "declined the request"),
        ]
        for upstream, body, expected, hint in cases:
            with self.subTest(upstream=upstream, hint=hint):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                opener.return_value.open.side_effect = HTTPError(
                    "https://api.paystack.co/transaction/initialize", upstream, "Rejected", {}, BytesIO(data)
                )
                status, result = self.call("POST", "/api/payments/checkout", {"amount": 1000})
                self.assertEqual(status, expected)
                self.assertIn(f"HTTP {upstream}", result["error"])
                self.assertIn(hint, result["error"])
                self.assertNotIn("sk_test_private", result["error"])
                self.assertNotIn("payer@example.test", result["error"])
        self.assertEqual(self.state()["balance"], 0)
        with connect(self.settings.database) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM checkout_intents").fetchone()[0], 0)

    @patch("backend.app.integrations.paystack.request_json")
    def test_paystack_unsuccessful_json_result_explains_validation_failure(self, remote):
        self.settings = replace(self.settings, paystack_key="sk_test_mock")
        remote.return_value = {"status": False, "message": "Currency not supported for this business"}
        self.assertIn("NGN", self.post("/api/payments/checkout", {"amount": 1000}, 400)["error"])

    @patch("backend.app.integrations.paystack.request_json")
    def test_checkout_verifies_provider_amount_and_reference_once(self, remote):
        self.settings = replace(self.settings, paystack_key="sk_test_mock")
        self.post("/api/pay-in", {"amount": 500}, 403)

        def checkout(url, headers, data):
            self.assertEqual(data["amount"], 2500)
            return {"status": True, "data": {"authorization_url": "https://checkout.paystack.com/test",
                                             "reference": data["reference"]}}

        remote.side_effect = checkout
        result = self.post("/api/payments/checkout", {"amount": 25})
        reference = {"reference": result["reference"]}
        remote.side_effect = None
        details = {**reference, "status": "success", "amount": 2501, "currency": "NGN",
                   "customer": {"email": "tester@example.test"}}
        remote.return_value = {"status": True, "data": details}
        self.post("/api/payments/confirm", reference, 409)
        details["amount"] = 2500
        self.post("/api/payments/confirm", reference)
        self.post("/api/payments/confirm", reference, 200)
        self.assertEqual(self.state()["balance"], 25)
        self.register("other@example.test")
        self.post("/api/payments/confirm", reference, 404)
        self.assertEqual(self.state()["balance"], 0)
