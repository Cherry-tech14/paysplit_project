import json
import tempfile
import unittest
from pathlib import Path

from backend.app.config import Settings
from backend.app.database import initialize
from backend.app.main import dispatch
from backend.app.validation import AppError


class ApiCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = Settings(Path(directory.name) / "test.sqlite3", legacy_demo=True)
        initialize(self.settings.database)
        self.token = ""

    def call(self, method, path, data=None):
        headers = {"Authorization": "Bearer " + self.token} if self.token else {}
        path, _, query = path.partition("?")
        try:
            return dispatch(self.settings, method, path, headers, json.dumps(data or {}).encode(), query=query)
        except AppError as error:
            return error.status, error.payload()

    def register(self, email="tester@example.test"):
        status, result = self.call("POST", "/api/register", {
            "name": "Test member", "email": email, "password": "test-password-123"
        })
        self.assertEqual(status, 200, result)
        self.token = result["token"]
        return result["user"]["id"]

    def post(self, path, data=None, expected=201):
        status, result = self.call("POST", path, data)
        self.assertEqual(status, expected, result)
        return result

    def state(self):
        status, result = self.call("GET", "/api/me")
        self.assertEqual(status, 200)
        return result
