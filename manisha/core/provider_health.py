"""Safe connectivity checks for OpenAI-compatible providers.

The check contacts only the configured /models endpoint and never includes
credentials or provider response bodies in its user-facing result.
"""
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


def _validated_base_url(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Provider URL is missing.")
    value = value.strip().rstrip("/")
    parsed = urlparse(value)
    host = (parsed.hostname or "").casefold()
    local = host in {"localhost", "127.0.0.1", "::1"}
    if parsed.username or parsed.password:
        raise ValueError("Provider URL must not contain credentials.")
    if parsed.query or parsed.fragment:
        raise ValueError("Provider URL must not contain a query or fragment.")
    if not parsed.netloc or not host:
        raise ValueError("Enter a valid provider URL.")
    if parsed.scheme != "https" and not (local and parsed.scheme == "http"):
        raise ValueError("Provider URL must use HTTPS (HTTP is allowed only for localhost).")
    return value


def _result(ok, status, message):
    return {"ok": bool(ok), "status": status, "message": message}


def check_provider_health(settings, api_key, opener=urlopen, timeout=8):
    """Check provider reachability using its authenticated models endpoint.

    Returns a small, secret-free status dictionary suitable for a Settings UI.
    """
    if not isinstance(api_key, str) or not api_key.strip():
        return _result(False, "needs_configuration", "Add an API key in Settings first.")
    try:
        base_url = _validated_base_url(settings.get("base_url", ""))
    except (AttributeError, ValueError):
        return _result(
            False, "invalid_configuration",
            "Provider URL is invalid. Use HTTPS, or HTTP only for localhost.",
        )
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        return _result(False, "invalid_configuration", "Connection timeout must be positive.")

    request = Request(
        base_url + "/models",
        headers={
            "Authorization": "Bearer " + api_key.strip(),
            "Accept": "application/json",
            "User-Agent": "MANISHA/0.3.0 (desktop-assistant)",
        },
        method="GET",
    )
    try:
        with opener(request, timeout=timeout) as response:
            status_code = getattr(response, "status", 200)
            if not 200 <= status_code < 300:
                return _result(False, "provider_error", f"Provider returned HTTP {status_code}.")
    except HTTPError as exc:
        if exc.code in {401, 403}:
            return _result(
                False, "authentication_failed",
                "Provider rejected the API key. Check the key and provider account.",
            )
        if exc.code == 429:
            return _result(
                False, "rate_limited",
                "Provider rate limit reached. Wait and try again.",
            )
        return _result(False, "provider_error", f"Provider returned HTTP {exc.code}.")
    except (URLError, TimeoutError, OSError):
        return _result(
            False, "unreachable",
            "Could not reach the provider. Check internet, URL and firewall settings.",
        )
    except Exception:
        return _result(False, "provider_error", "Provider health check failed unexpectedly.")

    return _result(True, "connected", "Provider connection successful.")
