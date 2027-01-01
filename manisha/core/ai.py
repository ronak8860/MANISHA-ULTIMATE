"""OpenAI-compatible chat client with bounded, registered tool execution."""
import json
import math

from manisha.core.task_session import TaskCancelledError
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

APP_VERSION = "0.3.0"
MAX_PROVIDER_RESPONSE_BYTES = 2_000_000
MAX_PROVIDER_TIMEOUT_SECONDS = 120
MAX_TOOL_ROUNDS = 8
MAX_TOOL_CALLS_PER_ROUND = 8
MAX_TOOL_ARGUMENT_BYTES = 65_536
MAX_TOOL_RESULT_CHARS = 64_000


class ProviderError(RuntimeError):
    pass


def chat_completion(
    settings, api_key, messages, timeout=45, opener=urlopen,
    tools=None, tool_executor=None, max_tool_rounds=4,
    max_tool_calls_per_round=8, max_tool_argument_bytes=16_384,
    max_tool_result_chars=32_000,
):
    if not api_key:
        raise ProviderError("API key is not configured. Open Settings to add it.")
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or (isinstance(timeout, float) and not math.isfinite(timeout))
            or not 1 <= timeout <= MAX_PROVIDER_TIMEOUT_SECONDS):
        raise ProviderError("Provider timeout must be between 1 and 120 seconds.")
    limits = (
        ("Tool-round limit", max_tool_rounds, 0, MAX_TOOL_ROUNDS),
        ("Tool-call limit", max_tool_calls_per_round, 1, MAX_TOOL_CALLS_PER_ROUND),
        ("Tool-argument size limit", max_tool_argument_bytes, 1, MAX_TOOL_ARGUMENT_BYTES),
        ("Tool-result size limit", max_tool_result_chars, 1, MAX_TOOL_RESULT_CHARS),
    )
    for label, value, minimum, maximum in limits:
        if (isinstance(value, bool) or not isinstance(value, int)
                or not minimum <= value <= maximum):
            raise ProviderError(f"{label} must be between {minimum} and {maximum}.")
    if tools and not callable(tool_executor):
        raise ProviderError("A trusted tool executor is required when tools are enabled.")

    url = settings["base_url"].rstrip("/") + "/chat/completions"
    conversation = [dict(message) for message in messages]

    for tool_round in range(max_tool_rounds + 1):
        body = {"model": settings["model"], "messages": conversation}
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        payload = json.dumps(body).encode("utf-8")
        request = Request(url, data=payload, headers={
            "Authorization": "Bearer " + api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"MANISHA/{APP_VERSION} (desktop-assistant)",
        }, method="POST")
        try:
            with opener(request, timeout=timeout) as response:
                raw_response = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
                if len(raw_response) > MAX_PROVIDER_RESPONSE_BYTES:
                    raise ProviderError("Provider response exceeded the safe 2,000,000-byte size limit.")
                data = json.loads(raw_response.decode("utf-8"))
        except HTTPError as exc:
            raise ProviderError(f"Provider returned HTTP {exc.code}. Response details were withheld for privacy.") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ProviderError("Could not reach the AI provider. Check the connection and provider settings.") from exc
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError("Provider returned an invalid response.") from exc

        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("Provider response did not contain an assistant message.") from exc

        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            content = message.get("content")
            if not isinstance(content, str):
                raise ProviderError("Provider response did not contain an assistant message.")
            return content

        if not tools or not callable(tool_executor):
            raise ProviderError("Provider requested a tool, but no tools are enabled.")
        if tool_round >= max_tool_rounds:
            raise ProviderError("Tool-call limit reached. Please narrow the request.")
        if not isinstance(tool_calls, list) or len(tool_calls) > max_tool_calls_per_round:
            raise ProviderError(
                f"Provider requested too many tools in one round; limit is {max_tool_calls_per_round}."
            )

        conversation.append(message)
        seen_call_ids = set()
        for call in tool_calls:
            call_id = None
            try:
                if not isinstance(call, dict):
                    raise ValueError("Malformed tool call.")
                call_id = call.get("id")
                if not isinstance(call_id, str) or not call_id or len(call_id) > 256:
                    raise ValueError("Malformed tool call identifier.")
                if call_id in seen_call_ids:
                    raise ValueError("Duplicate tool call identifier.")
                seen_call_ids.add(call_id)

                function = call.get("function")
                if not isinstance(function, dict):
                    raise ValueError("Malformed tool function.")
                name = function.get("name")
                raw_arguments = function.get("arguments", "{}")
                if not isinstance(name, str) or not name:
                    raise ValueError("Malformed tool name.")
                if not isinstance(raw_arguments, str):
                    raise ValueError("Tool arguments must be JSON text.")
                if len(raw_arguments.encode("utf-8")) > max_tool_argument_bytes:
                    raise ValueError("Tool arguments exceed the configured size limit.")
                arguments = json.loads(raw_arguments or "{}")
                if not isinstance(arguments, dict):
                    raise ValueError("Tool arguments must be a JSON object.")

                result = tool_executor(name, arguments)
                result_text = json.dumps(result, ensure_ascii=False, default=str)
                if len(result_text) > max_tool_result_chars:
                    result_text = json.dumps({
                        "status": "error",
                        "error": "Tool result exceeded the safe response-size limit. Do not assume the result was fully returned.",
                    })
            except TaskCancelledError:
                raise
            except Exception:
                # A failed or malformed tool call is reported to the model without
                # leaking exception text, paths, credentials, or provider internals.
                if call_id is None:
                    raise ProviderError("Provider returned a malformed tool call.")
                result_text = json.dumps({
                    "status": "error",
                    "error": "Tool call failed or its input was invalid. Do not assume the requested action completed.",
                })
            conversation.append({
                "role": "tool",
                "tool_call_id": call_id,
                "content": result_text,
            })

    raise ProviderError("The AI tool workflow ended unexpectedly.")
