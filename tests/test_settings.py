import pytest
from manisha.core.settings import SettingsStore

class FakeCredentialStore:
    def __init__(self): self.values = {}
    def set_password(self, service, username, password):
        self.values[(service, username)] = password
    def get_password(self, service, username):
        return self.values.get((service, username))

def test_settings_round_trip_keeps_api_key_out_of_json(tmp_path):
    credentials = FakeCredentialStore()
    store = SettingsStore(tmp_path, secret_backend=credentials)
    store.save({"provider":"openai-compatible","base_url":"https://api.openai.com/v1","model":"gpt-4o-mini"}, api_key="secret-token")
    assert store.load()["model"] == "gpt-4o-mini"
    assert store.get_api_key() == "secret-token"
    raw = (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert "secret-token" not in raw
    assert "api_key" not in raw

def test_settings_reject_invalid_url(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    try:
        store.save({"provider":"openai-compatible","base_url":"file:///tmp","model":"demo"})
    except ValueError:
        pass
    else:
        raise AssertionError("non-HTTPS provider URL must be rejected")

def test_settings_missing_file_uses_safe_defaults(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    settings = store.load()
    assert settings["model"] == ""
    assert settings["base_url"].startswith("https://")

def test_settings_allow_http_only_for_loopback(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    saved = store.save({"provider":"local","base_url":"http://127.0.0.1:11434/v1","model":"local-model"})
    assert saved["base_url"] == "http://127.0.0.1:11434/v1"


def test_speech_rate_is_saved_and_loaded_without_provider_setup(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    saved = store.save_speech_settings(True, rate=195)
    assert saved["speech_enabled"] == "true"
    assert saved["speech_rate"] == "195"
    assert store.load()["speech_rate"] == "195"


def test_speech_rate_rejects_out_of_range_values(tmp_path):
    import pytest
    store = SettingsStore(tmp_path, secret_backend=None)
    with pytest.raises(ValueError):
        store.save_speech_settings(True, rate=400)



def test_selected_speech_voice_is_persisted_without_provider_setup(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    saved = store.save_speech_settings(True, rate=180, voice_id="voice-hi")
    assert saved["speech_voice_id"] == "voice-hi"
    assert store.load()["speech_voice_id"] == "voice-hi"


def test_full_control_mode_is_off_by_default_and_persists_when_enabled(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    assert store.load()["full_control_enabled"] == "false"
    saved = store.save({
        "provider": "openai-compatible",
        "base_url": "https://api.openai.com/v1",
        "model": "demo",
        "full_control_enabled": "true",
    })
    assert saved["full_control_enabled"] == "true"
    assert store.load()["full_control_enabled"] == "true"


def test_full_control_mode_setting_normalizes_false_values(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    saved = store.save({
        "provider": "openai-compatible",
        "base_url": "https://api.openai.com/v1",
        "model": "demo",
        "full_control_enabled": "anything",
    })
    assert saved["full_control_enabled"] == "false"


def test_memory_context_sharing_is_off_by_default_and_persists_opt_in(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    assert store.load()["memory_context_enabled"] == "false"
    saved = store.save({
        "provider": "openai-compatible",
        "base_url": "https://api.openai.com/v1",
        "model": "demo",
        "memory_context_enabled": "true",
    })
    assert saved["memory_context_enabled"] == "true"
    assert store.load()["memory_context_enabled"] == "true"

def test_settings_keyring_failure_does_not_persist_provider_settings(tmp_path):
    class BrokenCredentialStore:
        def set_password(self, service, username, password):
            raise RuntimeError("credential store unavailable")
        def get_password(self, service, username):
            return None

    store = SettingsStore(tmp_path, secret_backend=BrokenCredentialStore())
    with pytest.raises(RuntimeError, match="credential store unavailable"):
        store.save({
            "provider": "openai-compatible",
            "base_url": "https://api.openai.com/v1",
            "model": "demo",
        }, api_key="secret-token")
    assert not (tmp_path / "settings.json").exists()


def test_settings_missing_credential_backend_does_not_persist_partial_config(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    with pytest.raises(RuntimeError, match="Secure credential storage"):
        store.save({
            "provider": "openai-compatible",
            "base_url": "https://api.openai.com/v1",
            "model": "demo",
        }, api_key="secret-token")
    assert not (tmp_path / "settings.json").exists()


def test_settings_rejects_unreasonably_long_provider_fields(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    with pytest.raises(ValueError, match="length"):
        store.save({
            "provider": "p" * 129,
            "base_url": "https://api.openai.com/v1",
            "model": "demo",
        })
    with pytest.raises(ValueError, match="length"):
        store.save({
            "provider": "local",
            "base_url": "https://example.com/" + "a" * 2050,
            "model": "demo",
        })
