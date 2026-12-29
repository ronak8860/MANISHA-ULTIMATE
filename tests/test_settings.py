import json
from manisha.core.settings import SettingsStore

def test_settings_round_trip_without_persisting_api_key(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    store.save({"provider": "openai-compatible", "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"}, api_key="secret")
    assert store.load()["model"] == "gpt-4o-mini"
    raw = (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert "secret" not in raw

def test_settings_reject_invalid_url(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    try:
        store.save({"provider": "openai-compatible", "base_url": "file:///tmp", "model": "demo"}, api_key="")
    except ValueError:
        pass
    else:
        raise AssertionError("non-HTTPS provider URL must be rejected")

def test_settings_missing_file_uses_safe_defaults(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=None)
    settings = store.load()
    assert settings["model"] == ""
    assert settings["base_url"].startswith("https://")
