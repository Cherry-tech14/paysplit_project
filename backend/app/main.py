import json
import logging
import mimetypes
import sqlite3
from contextlib import nullcontext
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

if not __package__:  # Also support python3 backend/app/main.py from a checkout.
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "backend.app"

from .config import FRONTEND, Settings
from .database import connect, initialize, transaction
from .models.user import session_user
from .routes import ROUTES
from .services.kyc_service import receive
from .validation import AppError

PUBLIC = {("POST", "/api/register"), ("POST", "/api/login"), ("POST", "/api/resend-confirmation")}
ASSETS = {
    "/": "index.html",
    "/pages/login.html": "index.html",
    "/css/style.css": "styles.css",
    "/css/auth.css": "styles.css",
    "/css/dashboard.css": "styles.css",
    "/css/responsive.css": "styles.css",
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


def dispatch(settings, method, path, headers, raw=b""):
    if (method, path) == ("GET", "/api/health"):
        return 200, {"ok": True, "providerMode": settings.public_features()["payments"]}
    if (method, path) == ("POST", "/api/kyc/webhook"):
        with connect(settings.database) as db:
            return 200, receive(db, settings, raw, headers.get("X-Dojah-Signature", ""))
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
    auth_header = headers.get("Authorization", "")
    token = auth_header[7:] if auth_header.startswith("Bearer ") else ""
    with connect(settings.database) as db, (transaction(db, write=False) if method == "GET" else nullcontext()):
        actor = session_user(db, token) if token else None
        if route not in PUBLIC and actor is None:
            raise AppError(401, "Sign in to continue.")
        return ROUTES[route](Request(settings, db, data, token, actor, resource_id))


class Handler(BaseHTTPRequestHandler):
    server_version = "PaySplit/1.0"

    def log_message(self, *_args):
        pass

    def send_bytes(self, status, content, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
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
            path = unquote(urlsplit(self.path).path)
            if not path.startswith("/api/") and self.command == "GET":
                return self.serve_static(path)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise AppError(400, "Invalid Content-Length.") from None
            if not 0 <= length <= 1_000_000:
                raise AppError(413, "Request too large.")
            status, result = dispatch(self.server.settings, self.command, path, self.headers, self.rfile.read(length))
        except AppError as error:
            status, result = error.status, error.payload()
        except sqlite3.OperationalError:
            logging.exception("Database operation failed")
            status, result = 503, {"error": "The database is temporarily unavailable."}
        except Exception:
            logging.exception("Request failed")
            status, result = 500, {"error": "The request could not be completed."}
        self.send_bytes(status, json.dumps(result, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    do_GET = do_POST = do_DELETE = handle_request


def serve():
    settings = Settings.from_env()
    initialize(settings.database)
    with ThreadingHTTPServer(("0.0.0.0", settings.port), Handler) as server:
        server.settings = settings
        print(f"PaySplit running at http://localhost:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    serve()
