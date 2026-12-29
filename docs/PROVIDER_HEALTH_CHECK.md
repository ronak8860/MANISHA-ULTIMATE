# Provider connectivity check

MANISHA can verify an OpenAI-compatible provider using its authenticated
`GET /models` endpoint. The check is intended for diagnostics in Settings;
it does not send a chat prompt, consume model tokens, or modify provider data.

## Result states

- `connected`: the endpoint returned a successful HTTP response.
- `needs_configuration`: no API key is available.
- `invalid_configuration`: the base URL or timeout is unsafe/invalid.
- `authentication_failed`: the provider returned HTTP 401 or 403.
- `rate_limited`: the provider returned HTTP 429.
- `unreachable`: DNS, network, timeout, or local firewall prevented connection.
- `provider_error`: another HTTP or unexpected provider failure occurred.

The result contains only a status and a short user-facing message. It never
returns the API key or provider response body. HTTPS is required, except HTTP
for loopback hosts (localhost, 127.0.0.1, and ::1).

A successful models-endpoint check proves basic authentication and endpoint
reachability only. It does not guarantee that the selected model exists,
supports chat completions, has available quota, or will successfully answer a
chat request.
