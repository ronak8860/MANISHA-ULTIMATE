"""FreeFall-derived listen-only Windows user-input takeover monitor.

Real user input cancels the active MANISHA task. Tagged SendInput events from
MANISHA are ignored. Hooks never swallow or modify user input.
"""
from __future__ import annotations

import sys
import threading
from threading import Event


class WindowsInputMonitor:
    def __init__(self, task_session):
        self.task_session = task_session
        self.error = None
        self._ready = threading.Event()
        self._stop_requested = Event()
        self._thread = None
        self._hook_thread_id = None

    def handle(self, kind, keycode, tagged):
        if tagged or not self.task_session.is_active():
            return
        self.task_session.stop("user_input_takeover")

    def _run(self):
        try:
            from manisha.core.freefall_interrupt_win import run_hook
            run_hook(self)
        except Exception as exc:
            self.error = f"Windows input monitor failed: {exc}"
            self.task_session.stop("user_input_monitor_failed")
            self._ready.set()

    def start(self):
        if not self.task_session.is_active():
            raise RuntimeError("Cannot monitor input for a stopped task.")
        if sys.platform != "win32":
            raise RuntimeError("Windows input takeover monitoring is available only on Windows.")
        self._thread = threading.Thread(
            target=self._run, name="manisha-user-input-monitor", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(2.0):
            self.error = "Windows input monitor startup timed out."
            self.task_session.stop("user_input_monitor_failed")
        if self.error:
            self.stop()
            raise RuntimeError(self.error)
        return self

    def stop(self):
        self._stop_requested.set()
        if sys.platform != "win32":
            return
        from manisha.core.freefall_interrupt_win import stop_hook
        stop_hook(self)
