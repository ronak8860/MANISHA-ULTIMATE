"""Short-lived authorization scope for one explicit user request."""
from threading import Event, Lock


class TaskSession:
    """Thread-safe task scope with one-shot stop callbacks for cleanup."""

    def __init__(self):
        self._active = Event()
        self._active.set()
        self._callback_lock = Lock()
        self._stop_callbacks = []

    def is_active(self):
        return self._active.is_set()

    def add_stop_callback(self, callback):
        """Register cleanup to run once when the task stops.

        If the session has already stopped, run the callback immediately so
        resources created late cannot miss the stop notification.
        """
        if not callable(callback):
            raise TypeError("Stop callback must be callable.")
        with self._callback_lock:
            if self._active.is_set():
                self._stop_callbacks.append(callback)
                return
        try:
            callback()
        except Exception:
            # Late cleanup must not undo or obscure an already completed stop.
            pass

    def stop(self):
        """Close authorization first, then run best-effort cleanup callbacks."""
        with self._callback_lock:
            if not self._active.is_set():
                return
            self._active.clear()
            callbacks = tuple(self._stop_callbacks)
            self._stop_callbacks.clear()
        for callback in callbacks:
            try:
                callback()
            except Exception:
                # A cleanup failure must never reopen or delay the stop state.
                continue

    def close(self):
        self.stop()
