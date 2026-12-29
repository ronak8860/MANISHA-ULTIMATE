"""Short-lived authorization scope for one explicit user request."""
from threading import Event


class TaskSession:
    """Thread-safe task scope that closes after completion or emergency stop."""

    def __init__(self):
        self._active = Event()
        self._active.set()

    def is_active(self):
        return self._active.is_set()

    def stop(self):
        self._active.clear()

    def close(self):
        self.stop()
