import json

from manisha.core.ai import chat_completion


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def test_chat_completion_executes_registered_tool_and_returns_final_answer():
    calls = []
    responses = iter([
        {"choices": [{"message": {
            "role": "assistant",
            "tool_calls": [{
                "id": "call_1",
                "type": "function",
                "function": {"name": "excel.workbook_info", "arguments": "{}"},
            }],
        }}]},
        {"choices": [{"message": {"role": "assistant", "content": "Workbook has one sheet."}}]},
    ])

    def opener(request, timeout):
        calls.append(json.loads(request.data.decode("utf-8")))
        return FakeResponse(next(responses))

    def executor(name, arguments):
        assert name == "excel.workbook_info"
        assert arguments == {}
        return {"sheets": ["Sheet1"]}

    answer = chat_completion(
        {"base_url": "https://example.test/v1", "model": "test-model"},
        "secret",
        [{"role": "user", "content": "Inspect my workbook"}],
        opener=opener,
        tools=[{"type": "function", "function": {
            "name": "excel.workbook_info",
            "description": "Inspect workbook",
            "parameters": {"type": "object", "properties": {}, "required": []},
        }}],
        tool_executor=executor,
    )

    assert answer == "Workbook has one sheet."
    assert calls[0]["tools"][0]["function"]["name"] == "excel.workbook_info"
    assert calls[1]["messages"][-2]["role"] == "assistant"
    assert calls[1]["messages"][-1]["role"] == "tool"
    assert json.loads(calls[1]["messages"][-1]["content"]) == {"sheets": ["Sheet1"]}


def test_chat_completion_does_not_execute_unregistered_tool():
    import pytest
    from manisha.core.ai import ProviderError

    response = FakeResponse({"choices": [{"message": {
        "role": "assistant",
        "tool_calls": [{
            "id": "call_bad",
            "type": "function",
            "function": {"name": "os.remove", "arguments": "{}"},
        }],
    }}]})

    from manisha.core.tool_registry import ToolNotFoundError
    from manisha.core.tool_registry import ToolRegistry

    registry = ToolRegistry()
    with pytest.raises(ProviderError, match="Tool execution failed"):
        chat_completion(
            {"base_url": "https://example.test/v1", "model": "test-model"},
            "secret",
            [{"role": "user", "content": "do something"}],
            opener=lambda request, timeout: response,
            tools=[{"type": "function", "function": {
                "name": "excel.workbook_info",
                "description": "Inspect workbook",
                "parameters": {"type": "object", "properties": {}, "required": []},
            }}],
            tool_executor=lambda name, arguments: registry.call(name, arguments),
        )
