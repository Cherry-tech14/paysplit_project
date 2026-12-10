import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ..validation import AppError


class NoRedirect(HTTPRedirectHandler):
    """Keep credential-bearing requests on the configured provider."""
    def redirect_request(self, *args):
        return None


class ProviderRejection(AppError):
    """Keep the upstream reason available to the adapter, separate from the public error."""

    def __init__(self, status_code, detail):
        super().__init__(400, "The provider declined the request. Check the details and try again.")
        self.status_code = status_code
        self.detail = detail


def request_json(url, headers, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(url, data=body, headers={"Accept": "application/json", "Content-Type": "application/json", **headers})
    try:
        with build_opener(NoRedirect()).open(request, timeout=10) as response:
            result = json.load(response)
    except HTTPError as error:
        with error:
            if 400 <= error.code < 500:
                try:
                    detail = json.loads(error.read(8192))
                except (ValueError, OSError):
                    detail = {}
                raise ProviderRejection(error.code, detail if isinstance(detail, dict) else {}) from None
        raise AppError(502, "The provider is unavailable. Try again later.") from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise AppError(502, "Could not reach the provider or read its response.") from None
    if not isinstance(result, dict):
        raise AppError(502, "Unexpected response from the provider.")
    return result
