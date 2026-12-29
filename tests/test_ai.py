from manisha.core.ai import chat_completion, ProviderError

class FakeResponse:
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self):
        return b'{"choices":[{"message":{"content":"Namaste!"}}]}'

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
