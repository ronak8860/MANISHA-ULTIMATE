import json
from urllib.error import HTTPError, URLError

import pytest

from manisha.core.provider_health import check_provider_health


class FakeResponse:
    def __init__(self, payload=b'{"data": []}', status=200):
        self.payload = payload
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def test_provider_health_reports_success_without_exposing_credentials():
    captured = {}

    def opener(request, timeout):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        captured["timeout"] = timeout
        return FakeResponse()

    result = check_provider_health(
        {"base_url": "https://api.example.test/v1", "model": "demo"},
        "secret-token",
        opener=opener,
    )

    assert result["ok"] is True
    assert result["status"] == "connected"
    assert captured["url"] == "https://api.example.test/v1/models"
    assert captured["authorization"] == "Bearer secret-token"
    assert captured["timeout"] > 0
    assert "secret-token" not in json.dumps(result)


def test_provider_health_requires_api_key():
    result = check_provider_health(
        {"base_url": "https://api.example.test/v1", "model": "demo"}, ""
    )
    assert result["ok"] is False
    assert result["status"] == "needs_configuration"


@pytest.mark.parametrize("base_url", [
    "file:///etc/passwd",
    "http://example.com/v1",
    "https://",
    "https://user:pass@example.com/v1",
])
def test_provider_health_rejects_unsafe_provider_urls(base_url):
    result = check_provider_health(
        {"base_url": base_url, "model": "demo"}, "secret-token"
    )
    assert result["ok"] is False
    assert result["status"] == "invalid_configuration"


def test_provider_health_allows_local_http_endpoint():
    def opener(request, timeout):
        assert request.full_url == "http://127.0.0.1:11434/v1/models"
        return FakeResponse()

    result = check_provider_health(
        {"base_url": "http://127.0.0.1:11434/v1", "model": "local-model"},
        "local-key",
        opener=opener,
    )
    assert result["ok"] is True


def test_provider_health_reports_auth_failure_without_echoing_response_body():
    def opener(request, timeout):
        raise HTTPError(
            request.full_url, 401, "Unauthorized", {}, None
        )

    result = check_provider_health(
        {"base_url": "https://api.example.test/v1", "model": "demo"},
        "secret-token",
        opener=opener,
    )
    assert result["ok"] is False
    assert result["status"] == "authentication_failed"
    assert "secret-token" not in json.dumps(result)


def test_provider_health_reports_network_failure():
    def opener(request, timeout):
        raise URLError("offline")

    result = check_provider_health(
        {"base_url": "https://api.example.test/v1", "model": "demo"},
        "secret-token",
        opener=opener,
    )
    assert result["ok"] is False
    assert result["status"] == "unreachable"
