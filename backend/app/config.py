import os
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"


@dataclass(frozen=True)
class Settings:
    database: Path
    port: int = 3000
    supabase_url: str = ""
    supabase_key: str = ""
    paystack_key: str = ""
    checkout_return_url: str = ""
    dojah_app_id: str = ""
    dojah_key: str = ""
    dojah_public_key: str = ""
    dojah_widget: str = ""
    resend_key: str = ""
    email_from: str = ""

    @classmethod
    def from_env(cls):
        return cls(
            database=Path(os.environ.get("PAYSplit_DB", BACKEND / "paysplit.sqlite3")),
            port=int(os.environ.get("PORT", "3000")),
            supabase_url=os.environ.get("SUPABASE_URL", "").rstrip("/"),
            supabase_key=os.environ.get("SUPABASE_ANON_KEY", ""),
            paystack_key=os.environ.get("PAYSTACK_TEST_SECRET_KEY", ""),
            checkout_return_url=os.environ.get("PAYSTACK_CALLBACK_URL", ""),
            dojah_app_id=os.environ.get("DOJAH_APP_ID", ""),
            dojah_key=os.environ.get("DOJAH_PRIVATE_KEY", ""),
            dojah_public_key=os.environ.get("DOJAH_PUBLIC_KEY", ""),
            dojah_widget=os.environ.get("DOJAH_WIDGET_ID", ""),
            resend_key=os.environ.get("RESEND_API_KEY", ""),
            email_from=os.environ.get("RESEND_FROM", ""),
        )

    @property
    def dojah_enabled(self):
        return any((self.dojah_key, self.dojah_app_id, self.dojah_public_key, self.dojah_widget))

    def public_features(self):
        return {
            "auth": "supabase" if self.supabase_url or self.supabase_key else "local",
            "payments": "paystack-test" if self.paystack_key else "demo",
            "kyc": "dojah" if self.dojah_enabled else "demo",
            "receipts": bool(self.resend_key and self.email_from),
        }
