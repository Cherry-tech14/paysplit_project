from .http_client import request_json
from ..validation import AppError


def authenticate(settings, email, password, name=None):
    if not settings.supabase_url.startswith("https://") or not settings.supabase_key:
        raise AppError(503, "Supabase Auth needs an HTTPS project URL and an API key.")
    payload = {"email": email, "password": password}
    endpoint = "/token?grant_type=password"
    if name is not None:
        endpoint = "/signup"
        payload["data"] = {"name": name}
    response = request_json(settings.supabase_url + "/auth/v1" + endpoint,
                            {"apikey": settings.supabase_key}, payload)
    if not response.get("access_token"):
        if name is not None:
            return None  # Supabase requires email confirmation before the first login.
        raise AppError(401, "Sign in with a confirmed email address.")
    identity = response.get("user") or {}
    if not identity.get("id") or str(identity.get("email", "")).lower() != email:
        raise AppError(502, "Supabase returned an incomplete identity.")
    return identity
