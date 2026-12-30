import pytest
import time

from manisha.core.wake_word import (
    VoskWakeWordListener, WakeWordSession, contains_wake_word,
)


def test_detects_manisha_as_a_standalone_word_case_insensitively():
    assert contains_wake_word("MANISHA, open Excel")
    assert contains_wake_word("hey Manisha")
    assert contains_wake_word("manisha")


def test_does_not_match_name_inside_another_word():
    assert not contains_wake_word("manishasomething")
    assert not contains_wake_word("humanisha")


def test_wake_session_only_triggers_when_asleep():
    session = WakeWordSession(wake_word="manisha", active_seconds=5)
    assert session.process_transcript("Manisha, hello", now=10) is True
    assert session.process_transcript("Manisha again", now=11) is False
    assert session.is_awake(now=14)
    assert session.is_awake(now=16) is False
    assert session.process_transcript("MANISHA", now=17) is True


def test_custom_wake_word_is_normalized():
    session = WakeWordSession(wake_word="Hey MANISHA")
    assert session.process_transcript("hey manisha", now=1) is True


def test_wake_callback_failure_does_not_drop_the_spoken_command():
    commands = []

    def broken_wake():
        raise RuntimeError("private callback detail")

    listener = VoskWakeWordListener(
        "unused-model",
        on_wake=broken_wake,
        on_command=commands.append,
    )

    listener._process_transcript("MANISHA open Excel")

    assert commands == ["open Excel"]
    assert listener.last_error == "Wake listener callback failed: RuntimeError"


def test_command_callback_failure_is_recorded_without_crashing_listener():
    listener = VoskWakeWordListener(
        "unused-model",
        on_wake=lambda: None,
        on_command=lambda command: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    listener._process_transcript("MANISHA open Excel")

    assert listener.last_error == "Wake listener callback failed: RuntimeError"


@pytest.mark.parametrize("duration", [float("nan"), float("inf"), float("-inf"), 0, -1, True, "5"])
def test_wake_session_rejects_invalid_active_durations(duration):
    import pytest
    with pytest.raises(ValueError):
        WakeWordSession(active_seconds=duration)


def test_wake_session_rejects_excessive_active_duration():
    import pytest
    with pytest.raises(ValueError):
        WakeWordSession(active_seconds=3601)


@pytest.mark.parametrize("now", [float("nan"), float("inf"), float("-inf"), "now", True])
def test_wake_session_rejects_invalid_clock_values(now):
    import pytest
    session = WakeWordSession()
    with pytest.raises(ValueError):
        session.is_awake(now=now)


@pytest.mark.parametrize("wake_word", ["", "   ", "x" * 129, None, 42])
def test_wake_session_rejects_invalid_wake_word(wake_word):
    import pytest
    with pytest.raises(ValueError):
        WakeWordSession(wake_word=wake_word)


def test_wake_session_rejects_oversized_transcripts_without_activating():
    import pytest
    session = WakeWordSession()
    with pytest.raises(ValueError):
        session.process_transcript("MANISHA " + ("x" * 16384), now=1)
    assert not session.is_awake(now=1)


@pytest.mark.parametrize("sample_rate", [True, False, 0, -1, 7999, 48001, 16000.5, "16000", float("nan")])
def test_listener_rejects_invalid_sample_rates(sample_rate):
    import pytest
    with pytest.raises(ValueError):
        VoskWakeWordListener("unused-model", lambda: None, sample_rate=sample_rate)


@pytest.mark.parametrize("callback", [None, "not-callable", 3])
def test_listener_requires_callable_wake_callback(callback):
    import pytest
    with pytest.raises(ValueError):
        VoskWakeWordListener("unused-model", callback)


@pytest.mark.parametrize("callback", ["not-callable", 3])
def test_listener_requires_callable_command_callback(callback):
    import pytest
    with pytest.raises(ValueError):
        VoskWakeWordListener("unused-model", lambda: None, on_command=callback)


@pytest.mark.parametrize("device", [True, -1, "", "x" * 257, 1.5])
def test_listener_rejects_invalid_audio_device_selector(device):
    import pytest
    with pytest.raises(ValueError):
        VoskWakeWordListener("unused-model", lambda: None, device=device)


def test_listener_closes_audio_stream_when_start_fails(tmp_path, monkeypatch):
    import sys
    import types
    import pytest

    model_dir = tmp_path / "vosk-model"
    model_dir.mkdir()
    events = []

    class BrokenStream:
        def start(self):
            events.append("start")
            raise OSError("device unavailable")

        def stop(self):
            events.append("stop")

        def close(self):
            events.append("close")

    sounddevice = types.ModuleType("sounddevice")
    sounddevice.RawInputStream = lambda **kwargs: BrokenStream()
    vosk = types.ModuleType("vosk")
    vosk.Model = lambda path: object()
    vosk.KaldiRecognizer = lambda model, rate: object()
    monkeypatch.setitem(sys.modules, "sounddevice", sounddevice)
    monkeypatch.setitem(sys.modules, "vosk", vosk)

    listener = VoskWakeWordListener(model_dir, lambda: None)
    with pytest.raises(OSError):
        listener.start()

    assert events == ["start", "stop", "close"]
    assert listener.running is False
    assert listener._stream is None
    assert listener._thread is None


def test_listener_stop_is_idempotent_and_reports_stream_cleanup_errors():
    class BrokenStream:
        def stop(self):
            raise OSError("private device detail")

        def close(self):
            raise RuntimeError("private close detail")

    listener = VoskWakeWordListener("unused-model", lambda: None)
    listener._stream = BrokenStream()
    listener.stop()
    assert listener._stream is None
    assert listener.last_error == "Audio stream close failed: RuntimeError"
    listener.stop()
    assert listener.last_error == "Audio stream close failed: RuntimeError"


def test_audio_queue_rejects_oversized_chunks_before_copying():
    listener = VoskWakeWordListener("unused-model", lambda: None)
    assert listener._enqueue_audio(b"x" * 65537) is False
    assert listener._audio.qsize() == 0
    assert listener.last_error == "Audio chunk exceeded the supported size."


def test_audio_queue_drops_oldest_chunk_when_full_without_growing():
    listener = VoskWakeWordListener("unused-model", lambda: None)
    for index in range(20):
        assert listener._enqueue_audio(bytes([index])) is True
    assert listener._enqueue_audio(b"newest") is True
    assert listener._audio.qsize() == 20
    assert listener._audio.get_nowait() == bytes([1])


def test_audio_queue_ignores_chunks_after_stop():
    listener = VoskWakeWordListener("unused-model", lambda: None)
    listener._stop.set()
    assert listener._enqueue_audio(b"audio") is False
    assert listener._audio.empty()
