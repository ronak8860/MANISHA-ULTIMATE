"""OpenAI-compatible chat client with bounded, registered tool execution."""
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

APP_VERSION = "0.3.0"


class ProviderError(RuntimeError):
    pass


def chat_completion(
    settings, api_key, messages, timeout=45, opener=urlopen,
    tools=None, tool_executor=None, max_tool_rounds=4,
):
    if not api_key:
        raise ProviderError("API key is not configured. Open Settings to add it.")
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
                data = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read(2048).decode("utf-8", errors="replace")
            raise ProviderError(f"Provider returned HTTP {exc.code}: {detail}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ProviderError(f"Could not reach the AI provider: {exc}") from exc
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

        conversation.append(message)
        for call in tool_calls:
            try:
                call_id = call["id"]
                function = call["function"]
                name = function["name"]
                arguments = json.loads(function.get("arguments") or "{}")
                if not isinstance(arguments, dict):
                    raise ValueError("Tool arguments must be a JSON object.")
                result = tool_executor(name, arguments)
                result_text = json.dumps(result, ensure_ascii=False, default=str)
            except Exception as exc:
                if isinstance(exc, ProviderError):
                    raise
                raise ProviderError(f"Tool execution failed: {exc}") from exc
            conversation.append({
                "role": "tool",
                "tool_call_id": call_id,
                "content": result_text,
            })

    raise ProviderError("The AI tool workflow ended unexpectedly.")
