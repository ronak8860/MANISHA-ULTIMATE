"""Offline wake-word detection using an explicitly installed Vosk model.

The microphone stream is processed locally. Audio chunks are transient and are
never written to disk or sent to a provider by this module.
"""
import json
import queue
import re
import threading
import time
from pathlib import Path


def _normalize_phrase(value):
    return " ".join(re.findall(r"[a-z0-9\u0900-\u097f]+", str(value).casefold(), flags=re.UNICODE))


def _wake_variants(wake_word):
    phrase = _normalize_phrase(wake_word)
    variants = [phrase] if phrase else []
    if phrase == "manisha":
        variants.extend(("मनीषा", "मनीशा", "मनिषा"))
    return variants


def contains_wake_word(transcript, wake_word="manisha"):
    words = _normalize_phrase(transcript).split()
    for variant in _wake_variants(wake_word):
        target = variant.split()
        if target and len(target) <= len(words):
            if any(words[index:index + len(target)] == target
                   for index in range(len(words) - len(target) + 1)):
                return True
    return False


def remove_wake_word(transcript, wake_word="manisha"):
    """Return speech after the first standalone wake phrase, including Hindi transcripts."""
    for phrase in _wake_variants(wake_word):
        pattern = r"(?<![a-z0-9\u0900-\u097f])" + r"\s+".join(
            re.escape(part) for part in phrase.split()
        ) + r"(?![a-z0-9\u0900-\u097f])"
        match = re.search(pattern, str(transcript), flags=re.IGNORECASE | re.UNICODE)
        if match:
            return str(transcript)[match.end():].lstrip(" ,.:;!?-").strip()
    return str(transcript).strip()


class WakeWordSession:
    """Small deterministic state machine preventing repeated wake events."""

    def __init__(self, wake_word="manisha", active_seconds=8):
        if not _normalize_phrase(wake_word):
            raise ValueError("Wake word cannot be empty.")
        if isinstance(active_seconds, bool) or not isinstance(active_seconds, (int, float)) or active_seconds <= 0:
            raise ValueError("Active duration must be positive.")
        self.wake_word = wake_word
        self.active_seconds = float(active_seconds)
        self._awake_until = 0.0

    def is_awake(self, now=None):
        return (time.monotonic() if now is None else now) < self._awake_until

    def process_transcript(self, transcript, now=None):
        current = time.monotonic() if now is None else now
        if self.is_awake(current) or not contains_wake_word(transcript, self.wake_word):
            return False
        self._awake_until = current + self.active_seconds
        return True

    def accept_command(self, now=None):
        """Accept a follow-up utterance and keep the hands-free session alive."""
        current = time.monotonic() if now is None else now
        if not self.is_awake(current):
            return False
        self._awake_until = current + self.active_seconds
        return True


class VoskWakeWordListener:
    """Background, local-only microphone listener for the configured wake word.

    Install the optional 'voice' dependencies and provide a Vosk model directory.
    The on_wake callback runs on the listener thread; GUI callers must marshal
    UI changes onto their main thread (for Tkinter, use root.after).
    """

    def __init__(self, model_path, on_wake, on_command=None, wake_word="manisha",
                 sample_rate=16000, active_seconds=30, device=None):
        self.model_path = Path(model_path)
        self.on_wake = on_wake
        self.on_command = on_command or (lambda transcript: None)
        self.wake_word = wake_word
        self.sample_rate = sample_rate
        self.device = device
        self.session = WakeWordSession(wake_word, active_seconds)
        self._audio = queue.Queue(maxsize=20)
        self._stop = threading.Event()
        self._thread = None
        self._stream = None
        self.last_error = None

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.running:
            return
        if not self.model_path.is_dir():
            raise FileNotFoundError(
                f"Vosk model folder not found: {self.model_path}. "
                "Install an offline speech model before enabling wake word."
            )
        try:
            import sounddevice as sd
            from vosk import Model, KaldiRecognizer
        except ImportError as exc:
            raise RuntimeError(
                "Wake word support requires the optional voice dependencies: "
                "install MANISHA with the voice extra."
            ) from exc

        model = Model(str(self.model_path))
        recognizer = KaldiRecognizer(model, self.sample_rate)
        self._stop.clear()
        self.last_error = None

        def audio_callback(indata, frames, callback_time, status):
            if self._stop.is_set():
                return
            chunk = bytes(indata)
            try:
                self._audio.put_nowait(chunk)
            except queue.Full:
                try:
                    self._audio.get_nowait()
                except queue.Empty:
                    pass
                try:
                    self._audio.put_nowait(chunk)
                except queue.Full:
                    pass

        self._stream = sd.RawInputStream(
            samplerate=self.sample_rate, blocksize=8000, device=self.device,
            dtype="int16", channels=1, callback=audio_callback,
        )
        self._thread = threading.Thread(
            target=self._consume, args=(recognizer,), name="MANISHA-WakeWord",
            daemon=True,
        )
        self._stream.start()
        self._thread.start()

    def _consume(self, recognizer):
        while not self._stop.is_set():
            try:
                chunk = self._audio.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                if not recognizer.AcceptWaveform(chunk):
                    continue
                result = json.loads(recognizer.Result())
                transcript = result.get("text", "").strip()
                if not transcript:
                    continue
                self._process_transcript(transcript)
            except (ValueError, json.JSONDecodeError):
                continue
            except Exception as exc:
                self.last_error = f"Wake listener processing failed: {exc.__class__.__name__}"
                continue

    def _notify(self, callback, *args):
        try:
            callback(*args)
        except Exception as exc:
            self.last_error = f"Wake listener callback failed: {exc.__class__.__name__}"

    def _process_transcript(self, transcript):
        if self.session.process_transcript(transcript):
            self._notify(self.on_wake)
            command = remove_wake_word(transcript, self.wake_word)
            if command:
                self._notify(self.on_command, command)
        elif self.session.accept_command():
            command = remove_wake_word(transcript, self.wake_word)
            self._notify(self.on_command, command or transcript)

    def stop(self):
        self._stop.set()
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)
        while True:
            try:
                self._audio.get_nowait()
            except queue.Empty:
                break
