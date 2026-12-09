import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ..validation import AppError


class NoRedirect(HTTPRedirectHandler):
    """Keep credential-bearing requests on the configured provider."""
    def redirect_request(self, *args):
        return None


def request_json(url, headers, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(url, data=body, headers={"Content-Type": "application/json", **headers})
    try:
        with build_opener(NoRedirect()).open(request, timeout=10) as response:
            result = json.load(response)
    except HTTPError as error:
        if 400 <= error.code < 500:
            raise AppError(400, "The provider declined the request. Check the details and try again.") from None
        raise AppError(502, "The provider is unavailable. Try again later.") from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise AppError(502, "Could not reach the provider or read its response.") from None
    if not isinstance(result, dict):
        raise AppError(502, "Unexpected response from the provider.")
    return result
