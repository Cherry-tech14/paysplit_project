from urllib.parse import urlencode

from ..links import confirmation_url
from .http_client import ProviderRejection, request_json
from ..validation import AppError


AUTH_ERRORS = {
    "email_not_confirmed": (
        403, "Confirm your email before signing in. Check your inbox and spam folder, or request a new link."
    ),
    "invalid_credentials": (401, "Email or password is incorrect."),
    "email_address_not_authorized": (
        403, "Supabase’s built-in sender only emails project team members. "
        "Use a team address for testing or configure custom SMTP in Supabase."
    ),
    "over_email_send_rate_limit": (
        429, "Supabase’s email sending limit was reached. Wait for the limit to reset before requesting another link."
    ),
    "invalid_api_key": (
        503, "Supabase rejected PaySplit’s API key. Check that the project URL and publishable or anon key "
        "belong to the same project."
    ),
    "signup_disabled": (403, "This Supabase project has disabled new sign-ups."),
    "email_provider_disabled": (403, "Email sign-in is disabled in the Supabase project."),
    "email_address_invalid": (400, "Supabase rejected the email address. Check the spelling and try again."),
    "weak_password": (400, "Choose a stronger password and try again."),
    "user_already_exists": (409, "An account with that email already exists.", "email_in_use"),
    "user_already_registered": (409, "An account with that email already exists.", "email_in_use"),
    "email_exists": (409, "An account with that email already exists.", "email_in_use"),
}

# Older Auth responses and API gateway errors may contain only a message.
LEGACY_CODES = {
    "email not confirmed": "email_not_confirmed",
    "invalid login credentials": "invalid_credentials",
    "email address not authorized": "email_address_not_authorized",
    "email rate limit exceeded": "over_email_send_rate_limit",
    "invalid api key": "invalid_api_key",
    "user not found": "user_not_found",
    "user already registered": "user_already_exists",
    "email already exists": "email_exists",
    "a user with this email address has already been registered": "user_already_exists",
}


def call(settings, endpoint, payload, *, redirect_to=None):
    if not settings.supabase_url.startswith("https://") or not settings.supabase_key:
        raise AppError(503, "Supabase Auth needs an HTTPS project URL and an API key.")
    url = settings.supabase_url + "/auth/v1" + endpoint
    if redirect_to:
        url += "?" + urlencode({"redirect_to": redirect_to})
    try:
        return request_json(url, {"apikey": settings.supabase_key}, payload)
    except ProviderRejection as error:
        detail = error.detail
        code = detail.get("error_code") or detail.get("code")
        if not isinstance(code, str):
            code = ""
        if code not in AUTH_ERRORS:
            message = detail.get("error_description") or detail.get("msg") or detail.get("message")
            code = LEGACY_CODES.get(str(message).lower().strip().rstrip("."), code)
        if endpoint == "/resend" and code in (
            "user_not_found", "email_exists", "user_already_exists", "email_already_confirmed"
        ):
            return {}  # Give the same acknowledgement for unknown and confirmed addresses.
        if code in AUTH_ERRORS:
            status, message, *public_code = AUTH_ERRORS[code]
            raise AppError(status, message, public_code[0] if public_code else code) from None
        if error.status_code == 429:
            raise AppError(429, "Supabase received too many requests. Wait before trying again.") from None
        raise AppError(400, "Supabase declined this request. Check the project’s Auth logs for this attempt.") from None
    except AppError:
        if endpoint in ("/signup", "/resend"):
            raise AppError(502, "PaySplit could not complete the email request with Supabase. "
                           "Check the project’s Auth logs and email sender (SMTP) settings.") from None
        raise AppError(502, "PaySplit could not complete sign-in with Supabase. Check the project’s Auth logs.") from None


def resend_confirmation(settings, email):
    call(settings, "/resend", {"type": "signup", "email": email}, redirect_to=confirmation_url(settings))


def authenticate(settings, email, password, name=None, *, profile=None):
    payload = {"email": email, "password": password}
    endpoint = "/token?grant_type=password"
    if name is not None:
        endpoint = "/signup"
        payload["data"] = {"name": name, **(profile or {})}
    response = call(settings, endpoint, payload,
                    redirect_to=confirmation_url(settings) if name is not None else None)
    token = response.get("access_token")
    identity = response.get("user")
    if name is not None and not token and identity is None:
        identity = response  # A pending signup can return the user at the top level.
    if (name is not None and not token and isinstance(identity, dict)
            and identity.get("identities") == []):
        # Supabase hides an existing account behind an empty identity list when
        # email confirmation is enabled, so this must be rejected explicitly.
        raise AppError(409, "An account with that email already exists.", "email_in_use")
    if not isinstance(identity, dict) or not identity.get("id") or str(identity.get("email", "")).lower() != email:
        raise AppError(502, "Supabase returned an incomplete identity.")
    if not token:
        if name is not None:
            return None
        raise AppError(502, "Supabase did not return a sign-in session.")
    if not settings.legacy_demo and not identity.get("email_confirmed_at"):
        if name is not None:
            return None
        raise AppError(403, "Confirm your email before signing in.", "email_not_confirmed")
    return identity
