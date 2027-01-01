from manisha.core.ai import chat_completion

class FakeResponse:
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, size=-1):
        payload = b'{"choices":[{"message":{"content":"ok"}}]}'
        return payload if size < 0 else payload[:size]

def test_chat_request_identifies_manisha_and_accepts_json():
    captured = {}
    def opener(request, timeout):
        captured.update({key.lower(): value for key, value in request.header_items()})
        return FakeResponse()

    chat_completion(
        {"base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"},
        "test-key",
        [{"role": "user", "content": "hello"}],
        opener=opener,
    )

    assert captured.get("user-agent", "").startswith("MANISHA/")
    assert captured.get("accept") == "application/json"
    assert captured.get("content-type") == "application/json"
