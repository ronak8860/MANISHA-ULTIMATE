"""Offline Windows speech output with a dedicated, interruptible worker thread."""
import html
import queue
import re
import threading


MAX_SPEECH_CHARS = 2000


def prepare_speech_text(text):
    """Convert common Markdown replies into readable speech and omit code/URLs."""
    value = str(text)
    value = re.sub(r"\`\`\`[\s\S]*?\`\`\`", " ", value)
    value = re.sub(r"\`([^\`]+)\`", r"\1", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value)
    value = re.sub(r"https?://\S+", " ", value)
    value = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", value)
    value = re.sub(r"(?m)^\s*[-*+]\s+", "", value)
    value = re.sub(r"(?m)^\s*>\s?", "", value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"[*_~|]", " ", value)
    value = html.unescape(value)
    return " ".join(value.split())


def _voice_details(voice):
    languages = []
    for language in getattr(voice, "languages", ()) or ():
        if isinstance(language, bytes):
            language = language.decode("utf-8", "ignore")
        language = str(language).lstrip("\x00\x05").strip()
        if language:
            languages.append(language)
    return {
        "id": str(getattr(voice, "id", "")),
        "name": str(getattr(voice, "name", "") or getattr(voice, "id", "Windows voice")),
        "languages": languages,
    }


class SpeechController:
    """Own a local TTS engine on one worker thread; never blocks the desktop UI."""

    def __init__(self, engine_factory=None, poll_interval=0.02, rate=175, voice_id=""):
        if isinstance(rate, bool) or not isinstance(rate, int) or not 120 <= rate <= 220:
            raise ValueError("Speech rate must be an integer between 120 and 220.")
        self._engine_factory = engine_factory or self._default_engine
        self._rate = rate
        self._voice_id = str(voice_id or "")
        self._poll_interval = max(0.001, float(poll_interval))
        self._commands = queue.Queue()
        self._idle = threading.Event()
        self._idle.set()
        self._ready = threading.Event()
        self._closed = False
        self.error = ""
        self.voice_warning = ""
        self._thread = threading.Thread(
            target=self._run, name="MANISHA-OfflineSpeech", daemon=True
        )
        self._thread.start()

    @staticmethod
    def _default_engine():
        import pyttsx3
        return pyttsx3.init()

    def speak(self, text):
        value = prepare_speech_text(text)
        if not value or len(value) > MAX_SPEECH_CHARS or self._closed or self.error:
            return False
        self._idle.clear()
        self._commands.put(("speak", value))
        return True

    def list_voices(self, timeout=3):
        """Return installed Windows voices; engine access stays on its owner thread."""
        if self._closed:
            raise RuntimeError("Speech controller is closed.")
        if not self._ready.wait(timeout=max(0, timeout)):
            raise TimeoutError("Windows voice engine did not initialize in time.")
        if self._closed:
            raise RuntimeError("Speech controller is closed.")
        if self.error:
            raise RuntimeError(self.error)
        event = threading.Event()
        result = {}
        self._commands.put(("list_voices", (event, result)))
        if not event.wait(timeout=max(0, timeout)):
            raise TimeoutError("Timed out while reading installed Windows voices.")
        if "error" in result:
            raise RuntimeError(result["error"])
        return result.get("voices", [])

    def stop(self):
        if self._closed:
            return
        self._discard_pending()
        self._idle.clear()
        self._commands.put(("stop", None))

    def _discard_pending(self):
        try:
            while True:
                self._commands.get_nowait()
                self._commands.task_done()
        except queue.Empty:
            pass

    def wait_until_idle(self, timeout=None):
        return self._idle.wait(timeout)

    def _run(self):
        engine = None
        try:
            engine = self._engine_factory()
            engine.setProperty("rate", self._rate)
            if self._voice_id:
                available = [_voice_details(item) for item in engine.getProperty("voices")]
                if self._voice_id in {item["id"] for item in available}:
                    engine.setProperty("voice", self._voice_id)
                else:
                    self.voice_warning = (
                        "Selected Windows voice is no longer installed; using System default."
                    )
            engine.startLoop(False)
            self._ready.set()
            running = True
            while running:
                try:
                    command, value = self._commands.get(timeout=self._poll_interval)
                except queue.Empty:
                    command, value = None, None
                if command == "close":
                    engine.stop()
                    running = False
                elif command == "stop":
                    engine.stop()
                    self._idle.set()
                elif command == "list_voices":
                    event, result = value
                    try:
                        result["voices"] = [
                            _voice_details(item) for item in engine.getProperty("voices")
                        ]
                    except Exception as exc:
                        result["error"] = str(exc)
                    finally:
                        event.set()
                elif command == "speak":
                    # New speech replaces any current utterance rather than queueing
                    # stale responses behind it.
                    engine.stop()
                    engine.say(value)
                if running:
                    engine.iterate()
                    if not engine.isBusy() and self._commands.empty():
                        self._idle.set()
                    else:
                        self._idle.clear()
        except Exception as exc:
            self.error = f"Offline speech is unavailable: {exc}"
            self._idle.set()
        finally:
            self._ready.set()
            if engine is not None:
                try:
                    engine.stop()
                except Exception:
                    pass
                try:
                    engine.endLoop()
                except Exception:
                    pass
            self._idle.set()

    def close(self, timeout=2):
        if self._closed:
            return
        self._closed = True
        self._discard_pending()
        self._commands.put(("close", None))
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=max(0, timeout))
