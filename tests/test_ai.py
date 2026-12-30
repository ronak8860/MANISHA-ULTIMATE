import io

import pytest
from urllib.error import HTTPError

from manisha.core.ai import chat_completion, ProviderError

class FakeResponse:
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, size=-1):
        payload = b'{"choices":[{"message":{"content":"Namaste!"}}]}'
        return payload if size < 0 else payload[:size]

def test_chat_completion_returns_assistant_text():
    captured = {}
    def opener(request, timeout):
        captured["url"] = request.full_url
        captured["authorization"] = request.get_header("Authorization")
        captured["timeout"] = timeout
        return FakeResponse()
    result = chat_completion(
        {"base_url":"https://example.com/v1", "model":"test-model"},
        "test-secret",
        [{"role":"user","content":"Hello"}],
        opener=opener,
    )
    assert result == "Namaste!"
    assert captured["url"] == "https://example.com/v1/chat/completions"
    assert captured["authorization"] == "Bearer test-secret"

def test_chat_completion_requires_api_key():
    try:
        chat_completion({"base_url":"https://example.com/v1","model":"x"}, "", [])
    except ProviderError as exc:
        assert "API key" in str(exc)
    else:
        raise AssertionError("missing API key should be rejected")


@pytest.mark.parametrize("timeout", [0, -1, 121, 10 ** 1000, float("inf"), float("nan"), True, "45"])
def test_chat_completion_rejects_invalid_timeout_before_network(timeout):
    called = []
    with pytest.raises(ProviderError, match="timeout"):
        chat_completion(
            {"base_url": "https://example.test/v1", "model": "test"},
            "secret",
            [{"role": "user", "content": "hello"}],
            timeout=timeout,
            opener=lambda *args, **kwargs: called.append(True),
        )
    assert called == []


@pytest.mark.parametrize("name,value", [
    ("max_tool_rounds", -1), ("max_tool_rounds", 9),
    ("max_tool_calls_per_round", 0), ("max_tool_calls_per_round", 9),
    ("max_tool_argument_bytes", 0), ("max_tool_argument_bytes", 65537),
    ("max_tool_result_chars", 0), ("max_tool_result_chars", 64001),
])
def test_chat_completion_rejects_unsafe_tool_limits_before_network(name, value):
    called = []
    with pytest.raises(ProviderError, match="limit"):
        chat_completion(
            {"base_url": "https://example.test/v1", "model": "test"},
            "secret",
            [{"role": "user", "content": "hello"}],
            opener=lambda *args, **kwargs: called.append(True),
            **{name: value},
        )
    assert called == []


def test_provider_http_error_body_is_never_exposed():
    error = HTTPError(
        "https://example.test/v1/chat/completions", 401, "Unauthorized", {},
        io.BytesIO(b'{"error":"secret-token private customer data"}'),
    )
    with pytest.raises(ProviderError) as caught:
        chat_completion(
            {"base_url": "https://example.test/v1", "model": "test"},
            "secret-token", [{"role": "user", "content": "hello"}],
            opener=lambda *args, **kwargs: (_ for _ in ()).throw(error),
        )
    assert "401" in str(caught.value)
    assert "secret-token" not in str(caught.value)
    assert "private customer data" not in str(caught.value)


def test_oversized_provider_response_is_rejected_with_bounded_read():
    class OversizedResponse:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self, size=-1):
            assert size == 2_000_001
            return b"x" * size

    with pytest.raises(ProviderError, match="size limit"):
        chat_completion(
            {"base_url": "https://example.test/v1", "model": "test"},
            "secret", [{"role": "user", "content": "hello"}],
            opener=lambda *args, **kwargs: OversizedResponse(),
        )
