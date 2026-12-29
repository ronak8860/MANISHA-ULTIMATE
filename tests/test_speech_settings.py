import pytest

from manisha.core.settings import SettingsStore


class FakeKeyring:
    def set_password(self, service, username, password):
        self.saved = password

    def get_password(self, service, username):
        return getattr(self, "saved", "")


def test_voice_preferences_save_without_configuring_cloud_provider(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=FakeKeyring())
    saved = store.save_voice_settings(
        enabled=False,
        model_path=str(tmp_path / "voice_models" / "vosk-model-small-hi-0.22"),
        language="hindi",
    )
    assert saved["wake_word_enabled"] == "false"
    assert saved["wake_model_language"] == "hindi"
    assert saved["wake_model_path"].endswith("vosk-model-small-hi-0.22")
    assert store.load()["model"] == ""


def test_voice_preferences_reject_unknown_language(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=FakeKeyring())
    with pytest.raises(ValueError, match="Unsupported"):
        store.save_voice_settings(False, "", "klingon")

def test_speech_output_is_disabled_by_default(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=FakeKeyring())
    assert store.load()["speech_enabled"] == "false"


def test_speech_output_preference_is_saved_without_cloud_provider(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=FakeKeyring())
    saved = store.save_voice_settings(
        enabled=False,
        model_path="",
        language="hindi",
        speech_enabled=True,
    )
    assert saved["speech_enabled"] == "true"
    assert saved["model"] == ""

def test_speech_preference_has_dedicated_save_without_cloud_provider(tmp_path):
    store = SettingsStore(tmp_path, secret_backend=FakeKeyring())
    saved = store.save_speech_settings(True)
    assert saved["speech_enabled"] == "true"
    assert saved["model"] == ""
    assert store.load()["speech_enabled"] == "true"
