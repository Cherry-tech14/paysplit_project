import json
import logging
import mimetypes
import sqlite3
from errno import EADDRINUSE
from contextlib import nullcontext
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic
from urllib.parse import parse_qsl, unquote, urlsplit

if not __package__:  # Also support python3 backend/app/main.py from a checkout.
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "backend.app"

from .config import FRONTEND, Settings
from .database import connect, initialize, transaction
from .integrations import hepaid, paystack
from .models.user import session_user
from .routes import ROUTES
from .services import payment_service, payout_service, salary_accounts
from .services.documents import Download
from .services.kyc_service import receive
from .tasks.scheduled_splits import run_periodically
from .validation import AppError

PUBLIC = {("POST", path) for path in ("/api/register", "/api/login", "/api/resend-confirmation", "/api/confirm-email",
                                     "/api/admin/login", "/api/admin/password-reset", "/api/admin/password-reset/confirm")}
RATE_LIMITED = PUBLIC | {("POST", "/api/kyc/start"), ("POST", "/api/payments/checkout"),
                         ("POST", "/api/salary/account"), ("POST", "/api/salary/sync"),
                         ("POST", "/api/beneficiaries/resolve")}
ASSETS = {
    "/": "index.html",
    "/css/style.css": "styles.css",
    "/css/auth.css": "styles.css",
    "/css/dashboard.css": "styles.css",
    "/css/responsive.css": "styles.css",
    "/pages/wallets.html": "pages/savings.html",
    "/app.js": "js/dashboard.js",
}


@dataclass
class Request:
    settings: Settings
    db: sqlite3.Connection
    data: dict
    token: str
    user: sqlite3.Row | None
    resource_id: str = ""

    @property
    def uid(self):
        if self.user is None:
            raise AppError(401, "Sign in to continue.")
        return self.user["id"]


def dispatch(settings, method, path, headers, raw=b"", *, query=""):
    if (method, path) == ("GET", "/api/health"):
        features = settings.public_features()
        return 200, {"ok": True, "providerMode": features["payments"], "authProvider": features["auth"],
                     "emailConfigured": features["receipts"], "kycProvider": features["kyc"],
                     "kycConfigured": settings.kyc_configured}
    if (method, path) == ("POST", "/api/kyc/webhook"):
        with connect(settings.database) as db:
            return 200, receive(db, settings, raw, headers.get("X-Dojah-Signature", ""))
    if (method, path) in {("POST", "/api/payments/webhook"), ("POST", "/api/hepaid/webhook")}:
        if path == "/api/hepaid/webhook" or headers.get("HePaid-Signature"):
            event = hepaid.webhook_event(settings, raw, headers.get("HePaid-Signature", ""))
        else:
            event = paystack.webhook_event(settings, raw, headers.get("X-Paystack-Signature", ""))
        if event:
            kind, reference = event
            with connect(settings.database) as db:
                if kind == "charge.success":
                    payment_service.receive_checkout(db, settings, reference)
                elif kind == "salary.charge":
                    salary_accounts.receive(db, settings, reference)
                elif kind in {"transfer.success", "transfer.failed", "transfer.reversed"}:
                    payout_service.receive(db, settings, reference)
        return 200, {"ok": True}
    route = method, path
    resource_id = ""
    if route not in ROUTES:
        prefix, _, resource_id = path.rpartition("/")
        route = method, prefix + "/{id}"
        if route not in ROUTES or not resource_id:
            raise AppError(404, "Endpoint not found.")
    try:
        data = json.loads(raw) if raw else {}
    except (ValueError, UnicodeDecodeError):
        raise AppError(400, "Invalid JSON request.") from None
    if not isinstance(data, dict):
        raise AppError(400, "Expected a JSON object.")
    if method == "GET" and query:
        try:
            data.update(parse_qsl(query, max_num_fields=20))
        except ValueError:
            raise AppError(400, "Invalid query parameters.") from None
    auth_header = headers.get("Authorization", "")
    token = auth_header[7:] if auth_header.startswith("Bearer ") else ""
    consistent_read = method == "GET" and path != "/api/banks"
    with connect(settings.database) as db, (transaction(db, write=False) if consistent_read else nullcontext()):
        actor = session_user(db, token) if token else None
        if route not in PUBLIC:
            if actor is None:
                raise AppError(401, "Sign in to continue.")
            admin_endpoint = path.startswith("/api/admin/")
            is_admin = actor["role"] == "admin"
            if admin_endpoint != is_admin and route != ("POST", "/api/logout"):
                raise AppError(403, "This account does not have access to that area.")
        return ROUTES[route](Request(settings, db, data, token, actor, resource_id))


class RequestLimit:
    def __init__(self):
        self.lock = Lock()
        self.window = None
        self.counts = {}

    def allow(self, key):
        with self.lock:
            window = int(monotonic() // 60)
            if window != self.window:
                self.counts.clear()
                self.window = window
            self.counts[key] = self.counts.get(key, 0) + 1
            return self.counts[key] <= 20


class Handler(BaseHTTPRequestHandler):
    server_version = "PaySplit/1.0"
    request_limit = RequestLimit()

    def log_message(self, *_args):
        pass

    def send_bytes(self, status, content, kind, *, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(content)

    def serve_static(self, path):
        relative = ASSETS.get(path, path.lstrip("/"))
        target = (FRONTEND / relative).resolve()
        if not target.is_relative_to(FRONTEND) or not target.is_file():
            return self.send_error(404)
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_bytes(200, target.read_bytes(), mime)

    def handle_request(self):
        try:
            address = urlsplit(self.path)
            path = unquote(address.path)
            if not path.startswith("/api/") and self.command == "GET":
                return self.serve_static(path)
            if (self.command, path) in RATE_LIMITED and not self.request_limit.allow((self.client_address[0], path)):
                raise AppError(429, "Too many requests. Wait a minute and try again.")
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise AppError(400, "Invalid Content-Length.") from None
            if not 0 <= length <= 1_000_000:
                raise AppError(413, "Request too large.")
            status, result = dispatch(self.server.settings, self.command, path, self.headers, self.rfile.read(length),
                                      query=address.query)
        except AppError as error:
            status, result = error.status, error.payload()
        except sqlite3.OperationalError:
            logging.exception("Database operation failed")
            status, result = 503, {"error": "The database is temporarily unavailable."}
        except Exception:
            logging.exception("Request failed")
            status, result = 500, {"error": "The request could not be completed."}
        if isinstance(result, Download):
            return self.send_bytes(status, result.content, result.content_type, filename=result.filename)
        self.send_bytes(status, json.dumps(result, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    do_GET = do_POST = do_PATCH = do_DELETE = handle_request


def serve():
    settings = Settings.from_env()
    initialize(settings.database)
    try:
        server = ThreadingHTTPServer(("0.0.0.0", settings.port), Handler)
    except OSError as error:
        if error.errno == EADDRINUSE:
            raise SystemExit(
                f"PaySplit cannot start: port {settings.port} is already in use. "
                "Stop the existing PaySplit process or set PORT to another value."
            ) from None
        raise
    with server:
        server.settings = settings
        stop = Event()
        Thread(target=run_periodically, args=(settings, stop), name="paysplit-jobs", daemon=True).start()
        print(f"PaySplit running at http://localhost:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        finally:
            stop.set()


if __name__ == "__main__":
    serve()
