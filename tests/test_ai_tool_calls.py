import json

import pytest

from manisha.core.ai import ProviderError, chat_completion


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        payload = json.dumps(self.payload).encode("utf-8")
        return payload if size < 0 else payload[:size]


def _tool_call(call_id="call_1", name="excel.workbook_info", arguments="{}"):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


def _tools():
    return [{"type": "function", "function": {
        "name": "excel.workbook_info",
        "description": "Inspect workbook",
        "parameters": {"type": "object", "properties": {}, "required": []},
    }}]


def test_chat_completion_executes_registered_tool_and_returns_final_answer():
    calls = []
    responses = iter([
        {"choices": [{"message": {
            "role": "assistant",
            "tool_calls": [_tool_call()],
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
        tools=_tools(),
        tool_executor=executor,
    )

    assert answer == "Workbook has one sheet."
    assert calls[0]["tools"][0]["function"]["name"] == "excel.workbook_info"
    assert calls[1]["messages"][-2]["role"] == "assistant"
    assert calls[1]["messages"][-1]["role"] == "tool"
    assert json.loads(calls[1]["messages"][-1]["content"]) == {"sheets": ["Sheet1"]}


def test_failed_tool_is_reported_safely_and_model_can_recover():
    calls = []
    responses = iter([
        {"choices": [{"message": {
            "role": "assistant",
            "tool_calls": [_tool_call(name="missing.tool")],
        }}]},
        {"choices": [{"message": {"role": "assistant", "content": "I could not run that tool."}}]},
    ])

    def opener(request, timeout):
        calls.append(json.loads(request.data.decode("utf-8")))
        return FakeResponse(next(responses))

    def executor(name, arguments):
        raise RuntimeError("secret-token / private path must not leak")

    answer = chat_completion(
        {"base_url": "https://example.test/v1", "model": "test-model"},
        "secret",
        [{"role": "user", "content": "do something"}],
        opener=opener,
        tools=_tools(),
        tool_executor=executor,
    )

    tool_result = json.loads(calls[1]["messages"][-1]["content"])
    assert answer == "I could not run that tool."
    assert tool_result["status"] == "error"
    assert "secret-token" not in calls[1]["messages"][-1]["content"]
    assert "private path" not in calls[1]["messages"][-1]["content"]


def test_oversized_tool_arguments_are_rejected_before_execution():
    calls = []
    responses = iter([
        {"choices": [{"message": {
            "role": "assistant",
            "tool_calls": [_tool_call(arguments=json.dumps({"large": "x" * 100}))],
        }}]},
        {"choices": [{"message": {"role": "assistant", "content": "Input was too large."}}]},
    ])
    executed = []

    def opener(request, timeout):
        calls.append(json.loads(request.data.decode("utf-8")))
        return FakeResponse(next(responses))

    answer = chat_completion(
        {"base_url": "https://example.test/v1", "model": "test-model"},
        "secret",
        [{"role": "user", "content": "do something"}],
        opener=opener,
        tools=_tools(),
        tool_executor=lambda name, args: executed.append((name, args)),
        max_tool_argument_bytes=20,
    )

    assert answer == "Input was too large."
    assert executed == []
    assert json.loads(calls[1]["messages"][-1]["content"])["status"] == "error"


def test_excessive_tool_calls_are_rejected_before_any_execution():
    response = FakeResponse({"choices": [{"message": {
        "role": "assistant",
        "tool_calls": [_tool_call(f"call_{index}") for index in range(3)],
    }}]})
    executed = []

    with pytest.raises(ProviderError, match="too many tools"):
        chat_completion(
            {"base_url": "https://example.test/v1", "model": "test-model"},
            "secret",
            [{"role": "user", "content": "do something"}],
            opener=lambda request, timeout: response,
            tools=_tools(),
            tool_executor=lambda name, args: executed.append((name, args)),
            max_tool_calls_per_round=2,
        )

    assert executed == []


def test_malformed_tool_call_without_id_fails_closed():
    response = FakeResponse({"choices": [{"message": {
        "role": "assistant",
        "tool_calls": [{"function": {"name": "excel.workbook_info", "arguments": "{}"}}],
    }}]})

    with pytest.raises(ProviderError, match="malformed tool call"):
        chat_completion(
            {"base_url": "https://example.test/v1", "model": "test-model"},
            "secret",
            [{"role": "user", "content": "do something"}],
            opener=lambda request, timeout: response,
            tools=_tools(),
            tool_executor=lambda name, args: {},
        )
