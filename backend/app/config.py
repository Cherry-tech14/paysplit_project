import json
import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"


@dataclass(frozen=True)
class Settings:
    database: Path
    port: int = 3000
    supabase_url: str = ""
    supabase_key: str = field(default="", repr=False)
    paystack_key: str = field(default="", repr=False)
    checkout_return_url: str = ""
    dojah_app_id: str = ""
    dojah_key: str = field(default="", repr=False)
    dojah_public_key: str = ""
    dojah_widget: str = ""
    resend_key: str = field(default="", repr=False)
    email_from: str = ""
    ninja_configured: bool = False
    didit_key: str = field(default="", repr=False)
    didit_workflow: str = ""
    didit_scenario: str = "approve"
    dojah_webhook_secret: str = field(default="", repr=False)
    paystack_dva_bank: str = ""
    public_url: str = ""
    legacy_demo: bool = False
    kyc_regions: dict = field(default_factory=dict)
    didit_bvn_workflow: str = ""
    didit_nin_workflow: str = ""
    identity_state: str = "NGA"
    liveness_required: bool = True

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
            ninja_configured=bool(os.environ.get("NINJA_API_KEY", "").strip()),
            didit_key=os.environ.get("DIDIT_SANDBOX_API_KEY", "").strip(),
            didit_workflow=os.environ.get("DIDIT_SANDBOX_WORKFLOW_ID", "").strip(),
            didit_scenario=os.environ.get("DIDIT_SANDBOX_SCENARIO", "").strip() or "approve",
            dojah_webhook_secret=os.environ.get("DOJAH_WEBHOOK_SECRET", "").strip(),
            paystack_dva_bank=os.environ.get("PAYSTACK_DVA_BANK", "").strip(),
            public_url=os.environ.get("PAYSplit_PUBLIC_URL", "").strip().rstrip("/"),
            legacy_demo=os.environ.get("PAYSplit_LEGACY_DEMO") == "1",
            kyc_regions=json.loads(os.environ.get("PAYSplit_KYC_REGIONS") or "{}"),
            didit_bvn_workflow=os.environ.get("DIDIT_BVN_WORKFLOW_ID", "").strip(),
            didit_nin_workflow=os.environ.get("DIDIT_NIN_WORKFLOW_ID", "").strip(),
        )

    @property
    def salary_provider(self):
        if self.paystack_key and self.paystack_dva_bank:
            return "paystack"
        return "demo" if self.kyc_mode == "demo" else "unconfigured"

    @property
    def kyc_mode(self):
        if self.didit_key or self.didit_workflow or self.didit_bvn_workflow or self.didit_nin_workflow:
            return "didit"
        if self.ninja_configured:
            return "ninja"
        if any((self.dojah_key, self.dojah_app_id, self.dojah_public_key, self.dojah_widget, self.dojah_webhook_secret)):
            return "dojah"
        if self.paystack_key or self.supabase_url or self.supabase_key:
            return "unconfigured"
        return "demo"

    def public_features(self):
        return {
            "auth": "supabase" if self.supabase_url or self.supabase_key else "local",
            "payments": "paystack-test" if self.paystack_key else "demo",
            "kyc": self.kyc_mode,
            "receipts": bool(self.resend_key and self.email_from),
        }
