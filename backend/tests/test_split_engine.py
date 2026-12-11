import sqlite3

from backend.app.database import connect
from backend.tests.support import ApiCase


class AssessmentExampleTests(ApiCase):
    def test_monthly_salary_matches_the_role_brief(self):
        self.register()
        self.post("/api/kyc/demo-verify", expected=200)
        for name, kind, value in (
            ("Support", "percent", 10), ("Mother", "fixed", 100_000),
            ("Brother", "fixed", 50_000), ("Reserve", "savings", 200_000),
        ):
            self.post("/api/rules", {"name": name, "type": kind, "value": value, "destination": name})
        self.post("/api/pay-in", {"amount": 600_000, "reference": "salary-01"})
        request = {"amount": 600_000, "cycle": "month-01"}
        result = self.post("/api/split", request)
        self.assertEqual((result["distributed"], result["remaining"]), (410_000, 190_000))
        self.post("/api/split", request, 409)
        status, wallet = self.call("GET", "/api/wallets")
        self.assertEqual(status, 200)
        self.assertEqual(wallet, {"balance": 190_000, "savings": 200_000, "currency": "NGN"})
        status, receipt = self.call("GET", "/api/receipts/" + result["splitId"])
        self.assertEqual(status, 200)
        self.assertEqual([entry["amount"] for entry in receipt["allocations"]],
                         [-60_000, -100_000, -50_000, -200_000])


class SplitTests(ApiCase):
    def setUp(self):
        super().setUp()
        self.register()
        self.post("/api/pay-in", {"amount": "100.05", "reference": "salary"})
        self.cycle = {"amount": "100.05", "cycle": "pay-01"}

    def test_rule_keeps_selected_beneficiary_separate_from_its_label(self):
        account = {"name": "Taylor Example", "bank": "First Bank", "account": "1234567890"}
        self.post("/api/beneficiaries", account)
        other_account = self.post("/api/beneficiaries", {**account, "bank": "Second Bank", "account": "1234567891"})
        data = {"type": "fixed", "value": 20, "beneficiaryId": other_account["id"], "destination": "Wrong name"}
        rule = self.post("/api/rules", data)
        self.assertEqual((rule["name"], rule["destination"], rule["beneficiaryId"]),
                         ("Taylor Example", "Taylor Example", other_account["id"]))
        self.post("/api/rules", {**data, "name": "Family support"}, 409)
        code, custom = self.call("PATCH", "/api/rules/" + rule["id"], {"name": "Family support"})
        self.assertEqual(code, 200)
        self.assertEqual((custom["name"], custom["destination"]), ("Family support", "Taylor Example"))
        self.assertEqual([item["beneficiaryId"] for item in self.state()["rules"]], [other_account["id"]])

        self.register("other@example.test")
        self.post("/api/rules", data, 400)
        self.assertEqual(self.state()["rules"], [])

    def test_percentage_rounding_savings_and_duplicate_cycle(self):
        self.post("/api/split", self.cycle, 403)
        self.post("/api/kyc/demo-verify", expected=200)
        self.post("/api/rules", {"name": "Rent", "type": "percent", "value": 10})
        rule = self.post("/api/rules", {"name": "Reserve", "type": "savings", "value": 12.34})
        result = self.post("/api/split", self.cycle)
        self.assertEqual(result["distributed"], 22.35)
        self.assertEqual(result["remaining"], 77.70)
        self.post("/api/split", self.cycle, 409)
        self.call("DELETE", "/api/rules/" + rule["id"])
        self.assertEqual(self.state()["wallet"], {"balance": 77.70, "savings": 12.34, "currency": "NGN"})
        receipt = self.call("GET", "/api/receipts/" + result["splitId"])[1]
        self.assertEqual([row["amount"] for row in receipt["allocations"]], [-10.01, -12.34])

    def test_unfunded_excess_and_empty_rules_leave_balance_intact(self):
        self.post("/api/kyc/demo-verify", expected=200)
        self.post("/api/split", self.cycle, 400)
        self.post("/api/rules", {"type": "fixed", "name": "Too much", "value": 150})
        self.post("/api/split", self.cycle, 400)
        self.post("/api/split", {**self.cycle, "amount": 200}, 400)
        self.assertEqual(len(self.state()["transactions"]), 1)
        self.assertEqual(self.state()["balance"], 100.05)

    def test_equal_percentage_rules_split_an_odd_kobo_exactly(self):
        self.post("/api/kyc/demo-verify", expected=200)
        self.post("/api/rules", {"type": "percent", "name": "First", "value": 50})
        self.post("/api/rules", {"type": "percent", "name": "Second", "value": 50})
        result = self.post("/api/split", self.cycle)
        self.assertEqual((result["distributed"], result["remaining"], result["balance"]), (100.05, 0, 0))
        receipt = self.call("GET", "/api/receipts/" + result["splitId"])[1]
        self.assertEqual([row["amountMinor"] for row in receipt["allocations"]], [-5003, -5002])

    def test_fractional_over_allocation_is_rejected_before_rounding(self):
        self.post("/api/kyc/demo-verify", expected=200)
        self.post("/api/rules", {"type": "percent", "name": "Full salary", "value": 100})
        self.post("/api/rules", {"type": "percent", "name": "Fraction of a kobo", "value": 0.01})
        self.post("/api/split", {"amount": "0.01", "cycle": "fractional"}, 400)
        self.assertEqual(self.state()["balance"], 100.05)

    def test_priority_resolves_even_fractional_shares(self):
        self.post("/api/kyc/demo-verify", expected=200)
        rule = {"type": "percent", "name": "Later", "value": 50}
        self.post("/api/rules", {**rule, "priority": 1000}, 400)
        self.post("/api/rules", rule)
        self.post("/api/rules", {**rule, "name": "Earlier", "priority": "1"})
        result = self.post("/api/split", self.cycle)
        receipt = self.call("GET", "/api/receipts/" + result["splitId"])[1]
        self.assertEqual([(row["description"], row["amountMinor"]) for row in receipt["allocations"]],
                         [("Earlier", -5003), ("Later", -5002)])

    def test_failed_allocation_rolls_back_the_entire_split(self):
        self.post("/api/kyc/demo-verify", expected=200)
        self.post("/api/rules", {"type": "fixed", "name": "Bills", "value": 10})
        with connect(self.settings.database) as db:
            db.execute("""CREATE TRIGGER fail_allocation BEFORE INSERT ON allocation_types
                          BEGIN SELECT RAISE(ABORT, 'test allocation failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.call("POST", "/api/split", self.cycle)
        self.assertEqual(len(self.state()["transactions"]), 1)
        self.assertEqual(self.state()["balance"], 100.05)
