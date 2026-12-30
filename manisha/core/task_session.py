"""Short-lived authorization scope for one explicit user request."""
from threading import Event, Lock


class TaskCancelledError(RuntimeError):
    """Raised when a stopped task attempts another action."""


class TaskSession:
    """Thread-safe task scope with one-shot stop callbacks for cleanup."""

    def __init__(self):
        self._active = Event()
        self._active.set()
        self._stopped = Event()
        self._stop_reason = None
        self._callback_lock = Lock()
        self._stop_callbacks = []

    def is_active(self):
        return self._active.is_set()

    @property
    def stop_reason(self):
        return self._stop_reason

    def wait_for_stop(self, timeout=None):
        """Wait for cancellation; return False when the timeout expires."""
        return self._stopped.wait(timeout)

    def raise_if_stopped(self):
        """Raise a typed cancellation signal before starting another action."""
        if not self.is_active():
            raise TaskCancelledError(self._stop_reason or "Task has been stopped.")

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

    def stop(self, reason="user_requested"):
        """Close authorization first, then run best-effort cleanup callbacks."""
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 120:
            raise ValueError("Stop reason must be 1–120 characters.")
        with self._callback_lock:
            if not self._active.is_set():
                return
            self._stop_reason = reason.strip()
            self._active.clear()
            self._stopped.set()
            callbacks = tuple(self._stop_callbacks)
            self._stop_callbacks.clear()
        for callback in callbacks:
            try:
                callback()
            except Exception:
                # A cleanup failure must never reopen or delay the stop state.
                continue

    def close(self):
        self.stop("completed")
