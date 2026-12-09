from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest.mock import patch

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
