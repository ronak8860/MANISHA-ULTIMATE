import time

from manisha.core.speech import SpeechController


class FakeEngine:
    def __init__(self):
        self.properties = {}
        self.spoken = []
        self.stopped = 0
        self.ended = False
        self.loop_started = False

    def setProperty(self, key, value):
        self.properties[key] = value

    def startLoop(self, use_driver_loop):
        assert use_driver_loop is False
        self.loop_started = True

    def iterate(self):
        pass

    def isBusy(self):
        return False

    def say(self, text):
        self.spoken.append(text)

    def stop(self):
        self.stopped += 1

    def endLoop(self):
        self.ended = True


def test_speech_controller_speaks_text_using_offline_engine():
    engine = FakeEngine()
    controller = SpeechController(engine_factory=lambda: engine, poll_interval=0.001)
    controller.speak("Namaste, main MANISHA hoon.")
    assert controller.wait_until_idle(timeout=1)
    controller.close()
    assert engine.loop_started
    assert engine.spoken == ["Namaste, main MANISHA hoon."]
    assert engine.ended


def test_new_utterance_interrupts_previous_utterance():
    engine = FakeEngine()
    controller = SpeechController(engine_factory=lambda: engine, poll_interval=0.001)
    controller.speak("Pehla lamba jawab")
    assert controller.wait_until_idle(timeout=1)
    controller.speak("Naya jawab")
    assert controller.wait_until_idle(timeout=1)
    controller.close()
    assert engine.spoken[-1] == "Naya jawab"


def test_stop_speaking_clears_pending_audio():
    engine = FakeEngine()
    controller = SpeechController(engine_factory=lambda: engine, poll_interval=0.001)
    controller.speak("Stop this")
    controller.stop()
    assert controller.wait_until_idle(timeout=1)
    controller.close()
    assert engine.stopped >= 1


def test_empty_or_oversized_text_is_not_queued():
    engine = FakeEngine()
    controller = SpeechController(engine_factory=lambda: engine, poll_interval=0.001)
    assert controller.speak("  ") is False
    assert controller.speak("x" * 2001) is False
    controller.close()
    assert engine.spoken == []


def test_unavailable_tts_backend_reports_clear_error():
    def unavailable():
        raise ImportError("pyttsx3 missing")
    controller = SpeechController(engine_factory=unavailable, poll_interval=0.001)
    assert controller.wait_until_idle(timeout=1)
    assert "pyttsx3" in controller.error
    controller.close()

def test_speech_text_skips_markdown_and_code_blocks():
    from manisha.core.speech import prepare_speech_text
    value = prepare_speech_text(
        "## Namaste **Ronak**\n[Open report](https://example.com)\n"
        "```python\nprint('secret')\n```"
    )
    assert value == "Namaste Ronak Open report"


def test_speech_text_removes_raw_urls_and_collapses_whitespace():
    from manisha.core.speech import prepare_speech_text
    assert prepare_speech_text("See https://example.com\n\nDone.") == "See Done."


def test_speech_controller_applies_configured_rate_to_local_voice():
    engine = FakeEngine()
    controller = SpeechController(engine_factory=lambda: engine, rate=190, poll_interval=0.001)
    controller.speak("Hello")
    assert controller.wait_until_idle(timeout=1)
    controller.close()
    assert engine.properties["rate"] == 190


def test_speech_controller_rejects_rate_outside_supported_range():
    import pytest
    with pytest.raises(ValueError):
        SpeechController(engine_factory=lambda: FakeEngine(), rate=500)


def test_speech_controller_lists_installed_voices_on_worker_thread():
    class Voice:
        id = "voice-en"
        name = "English Voice"
        languages = [b"\x05en-US"]

    engine = FakeEngine()
    engine.getProperty = lambda key: [Voice()] if key == "voices" else None
    controller = SpeechController(engine_factory=lambda: engine, poll_interval=0.001)
    voices = controller.list_voices(timeout=1)
    controller.close()
    assert voices == [{"id": "voice-en", "name": "English Voice", "languages": ["en-US"]}]


def test_speech_controller_applies_selected_installed_voice():
    engine = FakeEngine()
    engine.getProperty = lambda key: [type("Voice", (), {"id": "voice-hi", "name": "Hindi", "languages": []})()]
    controller = SpeechController(engine_factory=lambda: engine, voice_id="voice-hi", poll_interval=0.001)
    controller.speak("Namaste")
    assert controller.wait_until_idle(timeout=1)
    controller.close()
    assert engine.properties["voice"] == "voice-hi"


def test_speech_controller_falls_back_when_selected_voice_is_not_installed():
    engine = FakeEngine()
    engine.getProperty = lambda key: [] if key == "voices" else None
    controller = SpeechController(
        engine_factory=lambda: engine, voice_id="missing", poll_interval=0.001
    )
    assert controller.speak("Hello")
    assert controller.wait_until_idle(timeout=1)
    assert controller.error == ""
    assert "System default" in controller.voice_warning
    assert engine.spoken == ["Hello"]
    assert "voice" not in engine.properties
    controller.close()



def test_missing_selected_voice_falls_back_to_system_default():
    engine = FakeEngine()
    engine.getProperty = lambda key: [] if key == "voices" else None
    controller = SpeechController(
        engine_factory=lambda: engine, voice_id="removed-voice", poll_interval=0.001
    )
    assert controller.speak("Namaste")
    assert controller.wait_until_idle(timeout=1)
    warning = controller.voice_warning
    error = controller.error
    controller.close()
    assert error == ""
    assert "System default" in warning
    assert engine.spoken == ["Namaste"]
    assert "voice" not in engine.properties


def test_list_voices_rejects_use_after_controller_close():
    import pytest

    controller = SpeechController(engine_factory=lambda: FakeEngine(), poll_interval=0.001)
    controller.close()
    with pytest.raises(RuntimeError, match="closed"):
        controller.list_voices(timeout=0.01)
