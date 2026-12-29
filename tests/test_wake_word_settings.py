import json

from manisha.core.settings import SettingsStore


class FakeKeyring:
    def set_password(self, service, username, password):
        self.saved = (service, username, password)

    def get_password(self, service, username):
        return getattr(self, "saved", (None, None, ""))[2]


def test_wake_word_settings_default_to_microphone_off(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=FakeKeyring())
    assert store.load()["wake_word_enabled"] == "false"
    assert store.load()["wake_model_path"] == ""


def test_wake_word_settings_survive_provider_settings_save(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=FakeKeyring())
    store.save({
        "provider": "openai-compatible",
        "base_url": "https://api.example.com/v1",
        "model": "test-model",
        "wake_word_enabled": "true",
        "wake_model_path": str(tmp_path / "vosk-model"),
    })
    loaded = store.load()
    assert loaded["wake_word_enabled"] == "true"
    assert loaded["wake_model_path"] == str(tmp_path / "vosk-model")


def test_wake_word_setting_normalizes_boolean_values(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=FakeKeyring())
    store.save({
        "provider": "openai-compatible",
        "base_url": "https://api.example.com/v1",
        "model": "test-model",
        "wake_word_enabled": "yes",
    })
    assert json.loads(store.path.read_text())["wake_word_enabled"] == "true"
