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


class SpeechController:
    """Own a local TTS engine on one worker thread; never blocks the desktop UI."""

    def __init__(self, engine_factory=None, poll_interval=0.02, rate=175):
        if isinstance(rate, bool) or not isinstance(rate, int) or not 120 <= rate <= 220:
            raise ValueError("Speech rate must be an integer between 120 and 220.")
        self._engine_factory = engine_factory or self._default_engine
        self._rate = rate
        self._poll_interval = max(0.001, float(poll_interval))
        self._commands = queue.Queue()
        self._idle = threading.Event()
        self._idle.set()
        self._closed = False
        self.error = ""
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
            engine.startLoop(False)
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
