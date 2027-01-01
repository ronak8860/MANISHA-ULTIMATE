"""Secure, minimal provider configuration for MANISHA."""
import json
from pathlib import Path
from urllib.parse import urlparse

DEFAULTS = {
    "provider": "openai-compatible",
    "base_url": "https://api.openai.com/v1",
    "model": "",
    "wake_word_enabled": "false",
    "wake_model_path": "",
    "wake_model_language": "hindi",
    "speech_enabled": "false",
    "speech_rate": "175",
    "speech_voice_id": "",
    "full_control_enabled": "false",
    "memory_context_enabled": "false",
}

class SettingsStore:
    def __init__(self, directory, secret_backend="auto"):
        self.directory = Path(directory)
        self.path = self.directory / "settings.json"
        if secret_backend == "auto":
            try:
                import keyring
                self.secret_backend = keyring
            except Exception:
                self.secret_backend = None
        else:
            self.secret_backend = secret_backend

    def load(self):
        data = dict(DEFAULTS)
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                data.update({k: str(saved.get(k, data[k])) for k in DEFAULTS})
        except (OSError, ValueError, TypeError):
            pass
        return data

    @staticmethod
    def _validate_url(value):
        parsed = urlparse(value.strip())
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if parsed.scheme != "https" and not (local and parsed.scheme == "http"):
            raise ValueError("Provider URL must use HTTPS (HTTP is allowed only for localhost).")
        if not parsed.netloc:
            raise ValueError("Enter a valid provider URL.")
        return value.strip().rstrip("/")

    def save(self, settings, api_key=""):
        data = {key: str(settings.get(key, DEFAULTS[key])).strip() for key in DEFAULTS}
        data["wake_word_enabled"] = "true" if data["wake_word_enabled"].casefold() in {"1", "true", "yes", "on"} else "false"
        data["full_control_enabled"] = "true" if data["full_control_enabled"].casefold() in {"1", "true", "yes", "on"} else "false"
        data["memory_context_enabled"] = "true" if data["memory_context_enabled"].casefold() in {"1", "true", "yes", "on"} else "false"
        if not data["model"]:
            raise ValueError("Model name is required.")
        if (len(data["provider"]) > 128 or len(data["model"]) > 200
                or len(data["base_url"]) > 2048):
            raise ValueError("Provider settings length exceeds the allowed limit.")
        if api_key and (len(api_key) > 4096 or any(ch in api_key for ch in (chr(10), chr(13), chr(0)))):
            raise ValueError("API key length or format is invalid.")
        data["base_url"] = self._validate_url(data["base_url"])
        if not data["provider"]:
            raise ValueError("Provider name is required.")
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        if api_key.strip():
            if self.secret_backend is None:
                raise RuntimeError("Secure credential storage is unavailable. Install/configure Windows Credential Manager support.")
            # Store the secret first: if secure storage fails, do not persist a
            # provider configuration that appears ready but has no saved key.
            self.secret_backend.set_password("MANISHA", "provider_api_key", api_key.strip())
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(self.path)
        return data

    def get_api_key(self):
        if self.secret_backend is None:
            return ""
        try:
            return self.secret_backend.get_password("MANISHA", "provider_api_key") or ""
        except Exception:
            return ""

    def save_voice_settings(self, enabled, model_path, language, speech_enabled=None):
        """Persist local voice preferences without requiring a cloud AI provider."""
        if language not in {"hindi", "english"}:
            raise ValueError(f"Unsupported voice model language: {language}")
        data = self.load()
        data["wake_word_enabled"] = "true" if enabled else "false"
        data["wake_model_path"] = str(model_path).strip()
        data["wake_model_language"] = language
        if speech_enabled is not None:
            data["speech_enabled"] = "true" if speech_enabled else "false"
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(self.path)
        return data

    def save_speech_settings(self, enabled, rate=175, voice_id=""):
        """Persist local TTS toggle, speaking pace and installed voice selection."""
        if isinstance(rate, bool) or not isinstance(rate, int) or not 120 <= rate <= 220:
            raise ValueError("Speech rate must be an integer between 120 and 220.")
        data = self.load()
        data["speech_enabled"] = "true" if enabled else "false"
        data["speech_rate"] = str(rate)
        data["speech_voice_id"] = str(voice_id or "").strip()
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(self.path)
        return data
