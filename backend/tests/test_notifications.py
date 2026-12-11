from dataclasses import replace
from unittest.mock import patch

from backend.app.database import connect
from backend.app.services.notification_service import deliver_pending
from backend.app.validation import AppError
from backend.tests.support import ApiCase


class NotificationTests(ApiCase):
    def complete_split(self):
        self.register()
        self.assertFalse(self.state()["hasSavingsWallet"])
        self.assertTrue(self.post("/api/wallets/savings")["created"])
        self.assertFalse(self.post("/api/wallets/savings", expected=200)["created"])
        self.assertTrue(self.state()["hasSavingsWallet"])
        self.post("/api/kyc/demo-verify", expected=200)
        self.post("/api/pay-in", {"amount": 20})
        self.post("/api/rules", {"type": "savings", "name": "Reserve", "value": 5})
        request = {"amount": 20, "cycle": "notification-test"}
        split = self.post("/api/split", request)
        self.post("/api/split", request, 409)
        return split["splitId"]

    def test_split_notifications_and_account_export_are_scoped(self):
        split_id = self.complete_split()
        owner_token = self.token
        notices = self.call("GET", "/api/notifications")[1]
        self.assertEqual([(notice["splitId"], notice["title"]) for notice in notices], [(split_id, "Salary split completed")])
        self.assertEqual(self.state()["unreadNotifications"], 1)
        status, data = self.call("GET", "/api/account/export")
        self.assertEqual(status, 200)
        self.assertIn("split_manual", [event["action"] for event in data["auditEvents"]])
        self.assertNotIn(owner_token, str(data))
        self.assertNotIn("password_hash", str(data))
        self.register("another@example.test")
        self.assertEqual(self.call("GET", "/api/notifications"), (200, []))
        self.assertEqual(self.call("GET", "/api/account/export")[1]["transactions"], [])
        self.post("/api/notifications/read", expected=200)
        self.token = owner_token
        self.assertEqual(self.state()["unreadNotifications"], 1)
        self.post("/api/notifications/read", expected=200)
        self.assertEqual(self.state()["unreadNotifications"], 0)

    @patch("backend.app.integrations.resend.request_json")
    def test_automatic_email_retries_with_a_stable_key(self, remote):
        self.complete_split()
        self.settings = replace(self.settings, resend_key="fixture", email_from="receipts@example.test")
        remote.side_effect = [AppError(502, "Temporary email issue"), {"id": "fixture-email"}]
        with connect(self.settings.database) as db, patch("backend.app.services.notification_service.time.time", return_value=100) as time:
            self.assertEqual(deliver_pending(db, self.settings), 0)
            self.assertEqual(deliver_pending(db, self.settings), 0)
            time.return_value += 300
            self.assertEqual(deliver_pending(db, self.settings), 1)
            time.return_value += 300
            self.assertEqual(deliver_pending(db, self.settings), 0)
        self.assertEqual(remote.call_count, 2)
        first, second = [call.args for call in remote.call_args_list]
        self.assertEqual(first[1]["Idempotency-Key"], second[1]["Idempotency-Key"])
        self.assertEqual(second[2]["to"], ["tester@example.test"])
        self.assertEqual(second[2]["subject"], "Salary split completed")
