import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from unittest.mock import patch

from backend.app.database import connect
from backend.app.main import dispatch
from backend.app.models import user
from backend.app.security import password_hash
from backend.app.services.salary_accounts import next_date
from backend.app.tasks.scheduled_splits import process_pending
from backend.app.validation import AppError
from backend.tests.support import ApiCase


class SalaryProductTests(ApiCase):
    def setUp(self):
        super().setUp()
        self.settings = replace(self.settings, legacy_demo=False)

    def enroll(self, email="member@example.test", *, verified=True):
        credentials = {"email": email, "password": "member-password-123"}
        registration = {**credentials, "firstName": "Tayo", "lastName": "Ojo", "confirmPassword": credentials["password"]}
        self.token = ""
        self.post("/api/register", {**registration, "confirmPassword": "another-password"}, 400)
        pending = self.post("/api/register", registration, 200)
        self.assertTrue(pending["confirmationRequired"])
        self.assertNotIn("token", pending)
        self.assertEqual(self.call("GET", "/api/me")[0], 401)
        self.post("/api/confirm-email", {"token": pending["demoToken"]}, 200)
        self.post("/api/confirm-email", {"token": pending["demoToken"]}, 400)
        session = self.post("/api/login", credentials, 200)
        self.token = session["token"]
        self.post("/api/kyc/demo-verify", expected=403)
        self.post("/api/salary/account", expected=403)
        self.assertEqual(self.call("PATCH", "/api/profile", {
            "country": "NG", "phone": "0801 234 5678", "salaryDay": 31, "emailNotifications": False,
        })[1]["phone"], "+2348012345678")
        self.post("/api/salary/account", expected=403)
        if verified:
            self.post("/api/kyc/demo-verify", {"method": "NIN", "sampleIdentifier": "00000000000"}, 200)
            self.post("/api/salary/account")
            self.post("/api/salary/account", expected=200)
        return session["user"]["id"], self.token

    def save_rule(self, *, name="Split rule", active=True, priority=1, expected=201, **data):
        return self.post("/api/rules", {
            "name": name, "active": active, "confirmActivation": active, "priority": priority, "type": "fixed", **data,
        }, expected)

    def admin_token(self):
        with connect(self.settings.database) as db:
            if not user.by_email(db, "admin@example.test"):
                user.create(db, "Admin user", "admin@example.test", password_hash("admin-password-123"), role="admin")
        login = {"email": "admin@example.test", "password": "admin-password-123"}
        self.post("/api/login", login, 401)
        return self.post("/api/admin/login", login, 200)["token"]

    def test_profile_roles_and_priority_split_wallet_return_and_documents(self):
        uid, member_token = self.enroll()
        self.assertFalse(self.state()["profile"]["emailNotifications"])
        self.assertEqual(next_date(31, date(2028, 2, 1)), "2028-02-29")
        self.assertEqual(self.call("GET", "/api/admin/users")[0], 403)
        self.post("/api/pay-in", {"amount": 100}, 403)
        self.post("/api/split", {"amount": 100}, 403)
        self.post("/api/salary/run", {"amount": 100, "cycle": "other"}, 400)
        self.post("/api/salary/run", expected=404)

        rent = self.post("/api/wallets", {"name": "Rent", "category": "Housing", "target": 1000})
        food = self.post("/api/wallets", {"name": "Food", "category": "Essentials"})
        family = self.post("/api/beneficiaries", {
            "name": "Family", "category": "Family", "bank": "Demo bank", "account": "0123456789",
        })
        gifts = self.post("/api/beneficiaries", {
            "name": "Gifts", "category": "Gifts", "bank": "Demo bank", "account": "0123456790",
        })
        fields = {"walletId": rent["id"], "value": 700, "name": "Rent"}
        self.save_rule(**fields)
        self.save_rule(**fields, expected=409)
        self.save_rule(beneficiaryId=gifts["id"], value=500, priority=2, name="Gifts")
        food_rule = self.save_rule(walletId=food["id"], value=200, priority=3, name="Food")
        self.assertEqual(self.call("PATCH", "/api/rules/" + food_rule["id"],
                                   {"type": "percent", "value": 20, "confirmActivation": True})[0], 200)
        family_rule = self.save_rule(beneficiaryId=family["id"], value=50, priority=4, name="Family")

        admin = self.admin_token()
        self.token = admin
        self.assertEqual(self.call("GET", "/api/me")[0], 403)
        body = {"userId": uid, "amount": 1000, "reference": "salary-01", "confirmed": True}
        payment = self.post("/api/admin/salary-payins", body)
        self.assertEqual(payment["status"], "partial")
        self.assertEqual(self.post("/api/admin/salary-payins", body, 200)["splitId"], payment["splitId"])
        self.assertEqual(self.post("/api/admin/salary-payins", {**body, "amount": 1500}, 409)["error"],
                         "This salary reference belongs to a different payment.")
        second = self.post("/api/admin/salary-payins", {**body, "amount": 200, "reference": "salary-02"})
        self.assertEqual(second["status"], "additional_payment")
        self.assertEqual(self.call("GET", "/api/admin/users/" + uid)[1]["balances"]["balance"], 250)
        overview = self.call("GET", "/api/admin/overview")[1]
        self.assertEqual((overview["verifiedUsers"], overview["confirmedSalary"], overview["confirmedTestSalary"]), (1, 0, 1200))
        payments = self.call("GET", "/api/admin/salary-payins?runs=1&status=partial")[1]["payments"]
        self.assertEqual([row["id"] for row in payments], [payment["id"]])
        admin_payment = self.call("GET", "/api/admin/salary-payins/" + payment["id"])[1]
        self.assertEqual(admin_payment["adminRun"]["submittedAmount"], 1000)
        self.assertEqual(admin_payment["execution"]["remaining"], 50)

        self.token = member_token
        self.assertEqual(self.post("/api/salary/run", {"paymentId": payment["id"]}, 200)["splitId"], payment["splitId"])
        self.assertEqual(self.post("/api/salary/run", {"paymentId": second["id"]}, 409)["code"], "cycle_closed")
        receipt = self.call("GET", "/api/receipts/" + payment["splitId"])[1]
        self.assertEqual((receipt["salaryAmount"], receipt["remaining"]), (1000, 50))
        self.assertEqual([(entry["amount"], entry["requestedAmount"], entry["status"]) for entry in receipt["allocations"]],
                         [(-700, 700, "completed"), (0, 500, "skipped"), (-200, 200, "completed"), (-50, 50, "simulated")])
        skipped = receipt["allocations"][1]
        self.assertEqual((skipped["availableAmount"], skipped["priority"]), (300, 2))
        self.assertIn("Insufficient", skipped["outcome"])
        self.assertEqual(self.call("GET", "/api/wallets/" + rent["id"])[1]["balance"], 700)

        returned = {"walletId": rent["id"], "amount": 100, "reference": "return-01", "confirmed": True}
        self.post("/api/wallets/return", {**returned, "confirmed": False}, 400)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.call("POST", "/api/wallets/return", returned), range(4)))
        self.assertEqual(sorted(status for status, _ in results), [200, 200, 200, 201])
        self.assertEqual(len({result["transactionId"] for _, result in results}), 1)
        self.assertEqual(self.state()["balance"], 350)
        wallet_state = self.call("GET", "/api/wallets/" + rent["id"])[1]
        self.assertEqual((wallet_state["allocated"], wallet_state["returned"], wallet_state["balance"]), (700, 100, 600))
        filtered = self.call("GET", "/api/transactions?walletId=" + rent["id"] + "&kind=wallet_return")[1]
        self.assertEqual([entry["source"] for entry in filtered], ["Rent"])
        self.post("/api/wallets/return", {**returned, "amount": 601, "reference": "return-02"}, 400)
        status, statement = self.call("GET", "/api/statements/pdf")
        self.assertEqual(status, 200)
        self.assertTrue(statement.content.startswith(b"%PDF-"))
        self.assertIn(b"Wallet return", statement.content)
        csv = self.call("GET", "/api/statements/csv")[1].content
        self.assertIn(b"Closing balance (NGN),350.00", csv)
        self.assertNotIn(b"Wallet return", self.call("GET", "/api/statements/csv?to=1970-01-01")[1].content)
        self.assertEqual(self.call("GET", "/api/statements/pdf?from=2026-12-02&to=2026-12-01")[0], 400)
        status, document = self.call("GET", "/api/transaction-receipts/" + payment["splitId"])
        self.assertEqual(status, 200)
        self.assertIn(b"Remaining NGN 50.00", document.content)
        self.assertTrue(self.call("DELETE", "/api/rules/" + family_rule["id"])[1]["ok"])
        self.assertEqual(self.call("DELETE", "/api/beneficiaries/" + family["id"])[0], 200)
        historical = self.call("GET", "/api/receipts/" + payment["splitId"])[1]["allocations"][-1]
        self.assertEqual((historical["beneficiaryId"], historical["ruleId"], historical["destination"]),
                         (family["id"], family_rule["id"], "Family"))
        with connect(self.settings.database) as db:
            unbalanced = db.execute("SELECT transaction_id FROM ledger_postings GROUP BY transaction_id HAVING SUM(amount_minor) <> 0")
            self.assertEqual(unbalanced.fetchall(), [])
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

        self.enroll("someone-else@example.test")
        self.assertEqual(self.call("GET", "/api/transaction-receipts/" + payment["splitId"])[0], 404)
        self.assertEqual(self.call("GET", "/api/wallets/" + rent["id"])[0], 404)
        self.post("/api/salary/run", {"paymentId": payment["id"]}, 404)
        self.post("/api/wallets/return", returned, 404)

    def test_manual_and_automatic_runs_share_the_same_confirmed_payin(self):
        uid, member = self.enroll()
        self.token = self.admin_token()
        payment = self.post("/api/admin/salary-payins", {
            "userId": uid, "amount": 100, "reference": "queued", "confirmed": True,
        })
        self.assertEqual(payment["status"], "queued")
        self.assertIn("active split rule", payment["message"])
        self.token = member
        reserve = self.post("/api/wallets", {"name": "Reserve", "category": "Savings"})
        rule = self.save_rule(walletId=reserve["id"], value=25, active=False)
        self.post("/api/salary/run", {"paymentId": payment["id"]}, 400)
        self.assertEqual(self.call("PATCH", "/api/rules/" + rule["id"], {"active": True})[0], 400)
        activate = {"active": True, "confirmActivation": True}
        path = "/api/rules/" + rule["id"]
        self.assertEqual(self.call("PATCH", path, activate)[1]["status"], "active")
        review_request = {"paymentId": payment["id"]}
        review = self.post("/api/salary/review", review_request, 200)
        self.assertEqual(review["remaining"], 75)
        self.assertEqual(self.call("PATCH", path, {**activate, "value": 30})[0], 200)
        self.assertEqual(self.post("/api/salary/run", {**review_request, "review": review["review"]}, 409)["code"],
                         "review_required")
        review = self.post("/api/salary/review", review_request, 200)

        def jobs():
            with connect(self.settings.database) as db:
                return process_pending(db, self.settings)

        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(jobs)
            result = self.post("/api/salary/run", {**review_request, "review": review["review"]}, 200)
            future.result()
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.state()["balance"], 70)
        self.assertEqual(sum(row["type"] == "split" for row in self.state()["transactions"]), 1)

    def test_drafts_before_kyc_activation_and_account_closure(self):
        uid, token = self.enroll(verified=False)
        self.post("/api/kyc/demo-verify", {"method": "OTHER", "sampleIdentifier": "00000000000"}, 400)
        target = self.post("/api/wallets", {"name": "Bills", "category": "Bills", "description": "Monthly bills"})
        self.save_rule(walletId=target["id"], value=25, expected=403)
        self.save_rule(walletId=target["id"], value=25, priority=11, expected=400)
        draft = self.save_rule(walletId=target["id"], value=25, active=False)
        self.assertEqual(draft["status"], "draft")
        self.token = self.admin_token()
        self.post("/api/admin/salary-payins", {"userId": uid, "amount": 100, "reference": "blocked", "confirmed": True}, 403)
        admin = self.token
        self.token = token
        self.post("/api/kyc/demo-verify", {"method": "BVN", "sampleIdentifier": "12345678901"}, 400)
        self.post("/api/kyc/demo-verify", {"method": "BVN", "sampleIdentifier": "00000000000"}, 200)
        with connect(self.settings.database) as db:
            process_pending(db, self.settings)
        self.assertEqual(self.state()["salary"]["account"]["status"], "active")
        path = "/api/rules/" + draft["id"]
        self.assertEqual(self.call("PATCH", path, {"active": True, "confirmActivation": True})[0], 200)
        self.assertEqual(self.call("PATCH", path, {"active": False})[1]["status"], "paused")
        self.token = admin
        credit = self.post("/api/admin/salary-payins", {"userId": uid, "amount": 100, "reference": "funded", "confirmed": True})
        self.token = token
        self.assertEqual(self.call("DELETE", "/api/account")[0], 400)
        self.assertEqual(self.call("DELETE", "/api/account", {"currentPassword": "member-password-123"})[0], 200)
        self.assertEqual(self.call("GET", "/api/me")[0], 401)
        self.token = admin
        payment = self.call("GET", "/api/admin/salary-payins/" + credit["id"])[1]
        self.assertEqual((payment["amount"], payment["memberName"], payment["memberEmail"]), (100, "Closed account", None))

    @patch("backend.app.integrations.didit.request_json")
    def test_configured_regional_workflow_preserves_pending_review(self, provider):
        uid, _ = self.enroll(verified=False)
        self.settings = replace(self.settings, didit_key="test-key", didit_workflow="nigeria-workflow",
                                kyc_regions={"GH": {"name": "Ghana", "workflow": "document-workflow",
                                                    "phonePattern": r"\+233[0-9]{9}", "issuingState": "GHA",
                                                    "methodLabel": "Identity document", "livenessRequired": False}})
        self.assertEqual([item["code"] for item in self.state()["regions"]], ["NG", "GH"])
        profile = {"country": "GH", "phone": "+233 201 234 567", "currentPassword": "member-password-123"}
        self.assertEqual(self.call("PATCH", "/api/profile", {**profile, "phone": "+234 801 234 5678"})[0], 400)
        self.assertEqual(self.call("PATCH", "/api/profile", profile)[0], 200)
        session = {"session_id": "regional-session", "session_kind": "user", "workflow_id": "document-workflow",
                   "vendor_data": uid, "url": "https://verify.didit.me/temporary"}
        provider.return_value = session
        self.post("/api/kyc/start", {"method": "DOCUMENT"}, 200)
        provider.return_value = {**session, "status": "In Review"}
        pending = self.post("/api/kyc/refresh", expected=200)
        self.assertEqual((pending["stage"], pending["kyc"]), ("pending_review", False))
        provider.return_value = {**session, "status": "Approved", "id_verifications": [
            {"issuing_state": "GHA", "status": "Approved"},
        ]}
        decision = self.post("/api/kyc/refresh", expected=200)
        self.assertEqual((decision["stage"], decision["kyc"], decision["livenessRequired"]), ("approved", True, False))
        self.assertIsNone(self.state()["salary"]["account"])

    def test_admin_profile_changes_require_password_and_are_audited(self):
        self.token = self.admin_token()
        fields = {"firstName": "Ada", "lastName": "Okoro", "phone": "+234 801 234 5678"}
        status, _ = self.call("PATCH", "/api/admin/profile", {**fields, "currentPassword": "incorrect-password"})
        self.assertEqual(status, 403)
        status, _ = self.call("PATCH", "/api/admin/profile", {**fields, "currentPassword": "admin-password-123"})
        self.assertEqual(status, 200)
        profile = self.call("GET", "/api/admin/profile")[1]
        self.assertEqual((profile["firstName"], profile["lastName"], profile["phone"]), ("Ada", "Okoro", "+2348012345678"))
        with connect(self.settings.database) as db:
            actions = [row[0] for row in db.execute("SELECT action FROM audit_events WHERE user_id = ?", (profile["id"],))]
        self.assertIn("admin_profile_updated", actions)

    @patch("backend.app.integrations.paystack.create_recipient", return_value=("RCP_example", "Test Bank"))
    @patch("backend.app.integrations.paystack.resolve_account", return_value="Verified Account")
    def test_beneficiary_account_confirmation_and_history_masking(self, lookup, recipient):
        self.enroll()
        self.settings = replace(self.settings, paystack_key="sk_test_fixture")
        fields = {"name": "Family", "category": "Family", "account": "1234567890", "bankCode": "058", "narration": "Support"}
        self.post("/api/beneficiaries", fields, 400)
        recipient.assert_not_called()
        name = self.post("/api/beneficiaries/resolve", {"account": fields["account"], "bankCode": fields["bankCode"]}, 200)["accountName"]
        self.post("/api/beneficiaries", {**fields, "accountNameConfirmed": "Different account"}, 409)
        saved = self.post("/api/beneficiaries", {**fields, "accountNameConfirmed": name})
        detail = self.call("GET", "/api/beneficiaries/" + saved["id"])[1]
        self.assertEqual((detail["accountName"], detail["narration"], detail["account"]), ("Verified Account", "Support", "••••••7890"))
        self.assertNotIn(fields["account"], str(detail))

    @patch("backend.app.integrations.resend.request_json", return_value={"id": "sent"})
    def test_admin_password_reset_revokes_sessions_and_is_single_use(self, mail):
        self.token = self.admin_token()
        self.settings = replace(self.settings, resend_key="test-sender", email_from="test@example.test",
                                public_url="https://pay.example.test")
        self.post("/api/admin/password-reset", {"email": "unknown@example.test"}, 200)
        mail.assert_not_called()
        self.post("/api/admin/password-reset", {"email": "admin@example.test"}, 200)
        token = mail.call_args.args[2]["text"].split("#reset=")[1]
        fields = {"token": token, "password": "new-admin-password", "confirmPassword": "new-admin-password"}
        self.post("/api/admin/password-reset/confirm", fields, 200)
        self.assertEqual(self.call("GET", "/api/admin/profile")[0], 401)
        self.post("/api/admin/password-reset/confirm", fields, 400)
        self.post("/api/admin/login", {"email": "admin@example.test", "password": "admin-password-123"}, 401)
        self.post("/api/admin/login", {"email": "admin@example.test", "password": fields["password"]}, 200)

    @patch("backend.app.integrations.supabase.request_json")
    def test_hosted_auth_requires_email_confirmation_before_local_session(self, supabase):
        self.settings = replace(self.settings, configured_auth_provider="supabase",
                                supabase_url="https://pay.example.test", supabase_key="test")
        login = {"email": "test@example.test", "password": "password-that-is-valid"}
        identity = {"id": "provider-id", "email": login["email"]}
        supabase.return_value = {"access_token": "provider-token", "user": identity}
        self.assertEqual(self.post("/api/login", login, 403)["code"], "email_not_confirmed")
        identity["email_confirmed_at"] = "2026-12-10T15:00:00Z"
        self.post("/api/login", login, 200)

    @patch("backend.app.services.kyc_service.verified", return_value=True)
    @patch("backend.app.integrations.paystack.request_json")
    def test_paystack_dedicated_account_and_verified_deposits(self, provider, _verified):
        self.settings = replace(self.settings, legacy_demo=True)
        uid = self.register()
        self.assertEqual(self.call("PATCH", "/api/profile", {
            "firstName": "Tayo", "lastName": "Ojo", "country": "NG", "phone": "08012345678",
        })[0], 200)
        self.settings = replace(self.settings, legacy_demo=False, paystack_key="sk_test_fixture", paystack_dva_bank="test-bank")
        customer = {"id": 10, "customer_code": "CUS_test", "email": "tester@example.test"}
        account = {"id": 20, "account_number": "1234567890", "account_name": "PAYSTACK/TAYO OJO",
                   "bank": {"name": "Test Bank"}, "currency": "NGN", "active": True, "assigned": True, "customer": customer}
        provider.side_effect = [{"status": True, "data": value} for value in (customer, [], account)]
        self.assertEqual(self.post("/api/salary/account")["accountNumber"], "1234567890")
        self.assertEqual(provider.call_args.args[2], {"customer": "CUS_test", "preferred_bank": "test-bank"})
        self.post("/api/salary/account", expected=200)
        self.assertEqual(provider.call_count, 3)
        wallet = self.post("/api/wallets", {"name": "Reserve", "category": "Savings"})
        self.save_rule(walletId=wallet["id"], type="percent", value=25)

        event = {"domain": "test", "reference": "DVA-01", "amount": 10,
                 "authorization": {"channel": "dedicated_nuban"}}
        raw = json.dumps({"event": "charge.success", "data": event}).encode()
        signature = hmac.new(self.settings.paystack_key.encode(), raw, hashlib.sha512).hexdigest()
        with self.assertRaisesRegex(AppError, "signature"):
            dispatch(self.settings, "POST", "/api/payments/webhook", {"X-Paystack-Signature": "wrong"}, raw)
        provider.side_effect = None
        verified = {**event, "status": "success", "amount": 100_000, "currency": "NGN", "customer": customer,
                    "authorization": {"channel": "dedicated_nuban", "receiver_bank_account_number": "0000000000"},
                    "paid_at": "2026-11-30T23:50:00Z"}
        provider.return_value = {"status": True, "data": verified}
        headers = {"X-Paystack-Signature": signature}
        self.assertEqual(dispatch(self.settings, "POST", "/api/payments/webhook", headers, raw)[0], 200)
        self.assertEqual(self.state()["balance"], 0)
        verified["authorization"]["receiver_bank_account_number"] = account["account_number"]
        for _ in range(2):
            self.assertEqual(dispatch(self.settings, "POST", "/api/payments/webhook", headers, raw)[0], 200)
        self.assertEqual(self.state()["balance"], 1000)
        self.assertEqual(self.state()["salary"]["queued"]["cycle"], "2026-12")
        self.assertEqual(self.state()["user"]["id"], uid)
        with connect(self.settings.database) as db:
            self.assertEqual(process_pending(db, self.settings)["completed"], 1)
        self.assertEqual(self.state()["balance"], 750)
        self.post("/api/wallets/return", {"walletId": wallet["id"], "amount": 10, "reference": "return",
                                          "confirmed": True}, 403)
