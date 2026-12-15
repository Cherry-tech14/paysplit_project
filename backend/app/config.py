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
    configured_auth_provider: str = ""
    supabase_url: str = ""
    supabase_key: str = field(default="", repr=False)
    paystack_key: str = field(default="", repr=False)
    hepaid_key: str = field(default="", repr=False)
    hepaid_webhook_secret: str = field(default="", repr=False)
    hepaid_base_url: str = "https://hepaid-be-dev-14573850302.europe-west1.run.app/v1"
    hepaid_callback_url: str = ""
    hepaid_identity_type: str = "Bvn"
    hepaid_identity_number: str = field(default="", repr=False)
    configured_payment_provider: str = ""
    configured_salary_provider: str = ""
    configured_payout_provider: str = ""
    checkout_return_url: str = ""
    dojah_app_id: str = ""
    dojah_key: str = field(default="", repr=False)
    dojah_public_key: str = ""
    dojah_widget: str = ""
    resend_key: str = field(default="", repr=False)
    email_from: str = "PaySplit <no-reply@talentnation.ai>"
    smtp_host: str = "smtp.zeptomail.com"
    smtp_port: int = 465
    smtp_username: str = "emailapikey"
    smtp_password: str = field(default="", repr=False)
    smtp_security: str = ""
    smtp_timeout: float = 5
    email_transport: str = "auto"
    on_render: bool = False
    zeptomail_api_token: str = field(default="", repr=False)
    zeptomail_api_url: str = "https://api.zeptomail.com/v1.1/email"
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
            configured_auth_provider=os.environ.get("AUTH_PROVIDER", "").strip().lower(),
            supabase_url=os.environ.get("SUPABASE_URL", "").rstrip("/"),
            supabase_key=os.environ.get("SUPABASE_ANON_KEY", ""),
            paystack_key=os.environ.get("PAYSTACK_TEST_SECRET_KEY", ""),
            hepaid_key=os.environ.get("HEPAID_SECRET_KEY", "").strip(),
            hepaid_webhook_secret=os.environ.get("HEPAID_WEBHOOK_SECRET", "").strip(),
            hepaid_base_url=(os.environ.get("HEPAID_BASE_URL", "").strip()
                              or "https://hepaid-be-dev-14573850302.europe-west1.run.app/v1").rstrip("/"),
            hepaid_callback_url=(os.environ.get("HEPAID_CALLBACK_URL", "").strip()
                                 or os.environ.get("PAYMENT_CALLBACK_URL", "").strip()
                                 or os.environ.get("PAYSTACK_CALLBACK_URL", "").strip()),
            hepaid_identity_type=os.environ.get("HEPAID_TEST_IDENTITY_TYPE", "Bvn").strip() or "Bvn",
            hepaid_identity_number=os.environ.get("HEPAID_TEST_IDENTITY_NUMBER", "").strip(),
            configured_payment_provider=os.environ.get("PAYMENT_PROVIDER", "").strip().lower(),
            configured_salary_provider=os.environ.get("SALARY_PROVIDER", "").strip().lower(),
            configured_payout_provider=os.environ.get("PAYOUT_PROVIDER", "").strip().lower(),
            checkout_return_url=os.environ.get("PAYSTACK_CALLBACK_URL", ""),
            dojah_app_id=os.environ.get("DOJAH_APP_ID", ""),
            dojah_key=os.environ.get("DOJAH_PRIVATE_KEY", ""),
            dojah_public_key=os.environ.get("DOJAH_PUBLIC_KEY", ""),
            dojah_widget=os.environ.get("DOJAH_WIDGET_ID", ""),
            resend_key=os.environ.get("RESEND_API_KEY", ""),
            email_from=(os.environ.get("EMAIL_FROM", "").strip()
                        or os.environ.get("RESEND_FROM", "").strip()
                        or "PaySplit <no-reply@talentnation.ai>"),
            smtp_host=os.environ.get("SMTP_HOST", "").strip() or "smtp.zeptomail.com",
            smtp_port=int(os.environ.get("SMTP_PORT", "465")),
            smtp_username=os.environ.get("SMTP_USERNAME", "").strip() or "emailapikey",
            smtp_password=(os.environ.get("SMTP_PASSWORD", "").strip()
                           or os.environ.get("ZEPTOMAIL_SMTP_PASSWORD", "").strip()
                           or os.environ.get("SMTP_PASS", "").strip()),
            smtp_security=os.environ.get("SMTP_SECURITY", "").strip().lower(),
            smtp_timeout=float(os.environ.get("SMTP_TIMEOUT", "5")),
            email_transport=os.environ.get("EMAIL_TRANSPORT", "auto").strip().lower() or "auto",
            on_render=bool(os.environ.get("RENDER") or os.environ.get("RENDER_EXTERNAL_HOSTNAME")
                           or os.environ.get("RENDER_SERVICE_ID") or os.environ.get("VERCEL")),
            zeptomail_api_token=os.environ.get("ZEPTOMAIL_API_TOKEN", "").strip(),
            zeptomail_api_url=(os.environ.get("ZEPTOMAIL_API_URL", "").strip()
                               or "https://api.zeptomail.com/v1.1/email"),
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
        if self.configured_salary_provider == "hepaid":
            return "hepaid" if self.hepaid_key else "unconfigured"
        if self.configured_salary_provider == "paystack":
            return "paystack" if self.paystack_key and self.paystack_dva_bank else "unconfigured"
        if self.configured_salary_provider == "demo":
            return "demo" if self.kyc_mode == "demo" else "unconfigured"
        if self.paystack_key and self.paystack_dva_bank:
            return "paystack"
        if self.hepaid_key:
            return "hepaid"
        return "demo" if self.kyc_mode == "demo" else "unconfigured"

    @property
    def payment_provider(self):
        if self.configured_payment_provider in {"hepaid", "paystack", "demo"}:
            return self.configured_payment_provider
        if self.hepaid_key:
            return "hepaid"
        if self.paystack_key:
            return "paystack"
        return "demo"

    @property
    def payout_provider(self):
        if self.configured_payout_provider in {"hepaid", "paystack", "demo"}:
            return self.configured_payout_provider
        if self.salary_provider in {"hepaid", "paystack"}:
            return self.salary_provider
        return self.payment_provider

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

    @property
    def auth_provider(self):
        if self.configured_auth_provider in {"local", "supabase"}:
            return self.configured_auth_provider
        # Supabase Auth owns confirmation email delivery, so it must be opt-in.
        # Keeping it explicit protects PaySplit's SMTP confirmation flow when
        # Supabase credentials are present for other integrations.
        return "local"

    @property
    def kyc_configured(self):
        if self.kyc_mode == "didit":
            return bool(self.didit_key and self.didit_workflow)
        if self.kyc_mode == "dojah":
            return all((self.dojah_app_id, self.dojah_public_key, self.dojah_widget, self.dojah_webhook_secret))
        return self.kyc_mode == "demo"

    def public_features(self):
        return {
            "auth": self.auth_provider,
            "payments": f"{self.payment_provider}-test" if self.payment_provider in {"paystack", "hepaid"} else "demo",
            "kyc": self.kyc_mode,
            "receipts": bool((self.smtp_host and self.smtp_username and self.smtp_password and self.email_from)
                             or (self.zeptomail_api_token and self.email_from)
                             or (self.resend_key and self.email_from)),
        }
