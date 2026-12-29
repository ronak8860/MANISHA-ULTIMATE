"""OpenAI-compatible chat client using the Python standard library."""
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

APP_VERSION = "0.2.1"


class ProviderError(RuntimeError):
    pass


def chat_completion(settings, api_key, messages, timeout=45, opener=urlopen):
    if not api_key:
        raise ProviderError("API key is not configured. Open Settings to add it.")
    url = settings["base_url"].rstrip("/") + "/chat/completions"
    payload = json.dumps({"model": settings["model"], "messages": messages}).encode("utf-8")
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
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError("Provider response did not contain an assistant message.") from exc
