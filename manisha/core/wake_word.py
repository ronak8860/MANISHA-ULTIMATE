"""Offline wake-word detection using an explicitly installed Vosk model.

The microphone stream is processed locally. Audio chunks are transient and are
never written to disk or sent to a provider by this module.
"""
import json
import math
import queue
import re
import threading
import time
from pathlib import Path


def _normalize_phrase(value):
    if not isinstance(value, str):
        return ""
    return " ".join(re.findall(r"[a-z0-9\u0900-\u097f]+", value.casefold(), flags=re.UNICODE))


_MAX_WAKE_WORD_LENGTH = 128
_MAX_TRANSCRIPT_LENGTH = 16384
_MAX_ACTIVE_SECONDS = 3600
_MIN_SAMPLE_RATE = 8000
_MAX_SAMPLE_RATE = 48000
_MAX_AUDIO_CHUNK_BYTES = 65536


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
        if (not isinstance(wake_word, str) or not wake_word.strip()
                or len(wake_word) > _MAX_WAKE_WORD_LENGTH
                or not _normalize_phrase(wake_word)):
            raise ValueError("Wake word must be non-empty text within the supported length.")
        if (isinstance(active_seconds, bool)
                or not isinstance(active_seconds, (int, float))
                or not 0 < active_seconds <= _MAX_ACTIVE_SECONDS):
            raise ValueError("Active duration must be finite and between 0 and 3600 seconds.")
        self.wake_word = wake_word
        self.active_seconds = float(active_seconds)
        self._awake_until = 0.0

    @staticmethod
    def _clock_value(now):
        current = time.monotonic() if now is None else now
        if isinstance(current, bool) or not isinstance(current, (int, float)):
            raise ValueError("Clock value must be a finite number.")
        try:
            current = float(current)
        except (OverflowError, ValueError) as exc:
            raise ValueError("Clock value must be a finite number.") from exc
        if not math.isfinite(current):
            raise ValueError("Clock value must be a finite number.")
        return current

    def is_awake(self, now=None):
        return self._clock_value(now) < self._awake_until

    def process_transcript(self, transcript, now=None):
        if not isinstance(transcript, str) or len(transcript) > _MAX_TRANSCRIPT_LENGTH:
            raise ValueError("Transcript must be text within the supported length.")
        current = self._clock_value(now)
        if self.is_awake(current) or not contains_wake_word(transcript, self.wake_word):
            return False
        self._awake_until = current + self.active_seconds
        return True

    def accept_command(self, now=None):
        """Accept a follow-up utterance and keep the hands-free session alive."""
        current = self._clock_value(now)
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
        if not callable(on_wake):
            raise ValueError("Wake callback must be callable.")
        if on_command is not None and not callable(on_command):
            raise ValueError("Command callback must be callable.")
        if (isinstance(sample_rate, bool) or not isinstance(sample_rate, int)
                or not _MIN_SAMPLE_RATE <= sample_rate <= _MAX_SAMPLE_RATE):
            raise ValueError("Sample rate must be an integer between 8000 and 48000 Hz.")
        if isinstance(device, bool) or (
                device is not None and not (
                    (isinstance(device, int) and device >= 0)
                    or (isinstance(device, str) and 0 < len(device) <= 256 and device.strip())
                )):
            raise ValueError("Audio device must be a non-negative index or a short device name.")
        self.model_path = Path(model_path)
        self.on_wake = on_wake
        self.on_command = on_command or (lambda transcript: None)
        self.wake_word = wake_word
        self.sample_rate = sample_rate
        self.device = device
        self.session = WakeWordSession(wake_word, active_seconds)
        self._audio = queue.Queue(maxsize=20)
        self._stop = threading.Event()
        self._lifecycle_lock = threading.RLock()
        self._thread = None
        self._stream = None
        self.last_error = None

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        with self._lifecycle_lock:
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
            while True:
                try:
                    self._audio.get_nowait()
                except queue.Empty:
                    break

            def audio_callback(indata, frames, callback_time, status):
                self._enqueue_audio(indata)

            stream = sd.RawInputStream(
                samplerate=self.sample_rate, blocksize=8000, device=self.device,
                dtype="int16", channels=1, callback=audio_callback,
            )
            thread = threading.Thread(
                target=self._consume, args=(recognizer,), name="MANISHA-WakeWord",
                daemon=True,
            )
            self._stream = stream
            self._thread = thread
            try:
                stream.start()
                thread.start()
            except Exception:
                self._stop.set()
                self._stream = None
                self._thread = None
                try:
                    stream.stop()
                except Exception:
                    pass
                try:
                    stream.close()
                except Exception:
                    pass
                raise

    def _enqueue_audio(self, indata):
        """Queue one bounded audio chunk, dropping the oldest chunk on overflow."""
        if self._stop.is_set():
            return False
        try:
            if len(indata) > _MAX_AUDIO_CHUNK_BYTES:
                self.last_error = "Audio chunk exceeded the supported size."
                return False
            chunk = bytes(indata)
            self._audio.put_nowait(chunk)
            return True
        except queue.Full:
            try:
                self._audio.get_nowait()
            except queue.Empty:
                pass
            try:
                self._audio.put_nowait(chunk)
                return True
            except queue.Full:
                return False
        except Exception as exc:
            self.last_error = f"Audio callback failed: {exc.__class__.__name__}"
            return False

    def _consume(self, recognizer):
        while not self._stop.is_set():
            try:
                chunk = self._audio.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                if not recognizer.AcceptWaveform(chunk):
                    continue
                raw_result = recognizer.Result()
                if not isinstance(raw_result, str) or len(raw_result) > _MAX_TRANSCRIPT_LENGTH * 2:
                    self.last_error = "Wake listener result exceeded the supported size."
                    continue
                result = json.loads(raw_result)
                transcript = result.get("text", "")
                if not isinstance(transcript, str) or len(transcript) > _MAX_TRANSCRIPT_LENGTH:
                    self.last_error = "Wake listener transcript exceeded the supported size."
                    continue
                transcript = transcript.strip()
                if transcript:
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
        if not isinstance(transcript, str) or len(transcript) > _MAX_TRANSCRIPT_LENGTH:
            self.last_error = "Wake listener transcript exceeded the supported size."
            return
        if self.session.process_transcript(transcript):
            self._notify(self.on_wake)
            command = remove_wake_word(transcript, self.wake_word)
            if command:
                self._notify(self.on_command, command)
        elif self.session.accept_command():
            command = remove_wake_word(transcript, self.wake_word)
            self._notify(self.on_command, command or transcript)

    def stop(self):
        with self._lifecycle_lock:
            self._stop.set()
            stream, self._stream = self._stream, None
            thread = self._thread
            if stream is not None:
                try:
                    stream.stop()
                except Exception as exc:
                    self.last_error = f"Audio stream stop failed: {exc.__class__.__name__}"
                try:
                    stream.close()
                except Exception as exc:
                    self.last_error = f"Audio stream close failed: {exc.__class__.__name__}"
            while True:
                try:
                    self._audio.get_nowait()
                except queue.Empty:
                    break

        # Never hold the lifecycle lock while joining: user callbacks run on
        # the consumer thread and may themselves request stop().
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)
            if thread.is_alive():
                self.last_error = "Wake listener thread did not stop within 2 seconds."
            else:
                with self._lifecycle_lock:
                    if self._thread is thread:
                        self._thread = None
