"""Guarded Windows desktop input primitives for task-scoped MANISHA automation.

The controller is deliberately backend-injected so policy can be tested without
moving a real mouse or typing into the user's desktop.
"""
from __future__ import annotations


class DesktopControlError(RuntimeError):
    """Raised when a desktop action is unsafe or unavailable."""


_SAFE_KEYS = {
    "enter", "tab", "esc", "left", "right", "up", "down",
    "backspace", "delete", "home", "end", "pageup", "pagedown", "space",
}
_SAFE_SHORTCUTS = {"ctrl+a", "ctrl+c", "ctrl+z", "ctrl+y"}


class DesktopController:
    """Execute bounded mouse/keyboard actions only inside an active task."""

    def __init__(self, backend, *, task_session, full_control_enabled=False,
                 emergency_stopped=False):
        self.backend = backend
        self.task_session = task_session
        self.full_control_enabled = bool(full_control_enabled)
        self.emergency_stopped = bool(emergency_stopped)

    def _authorize(self):
        if self.emergency_stopped:
            raise DesktopControlError("Emergency Stop is active.")
        if not self.full_control_enabled:
            raise DesktopControlError("Full Control Mode is not enabled.")
        if self.task_session is None or not self.task_session.is_active():
            raise DesktopControlError("An active task session is required.")

    def click(self, x, y):
        self._authorize()
        if (isinstance(x, bool) or not isinstance(x, int)
                or isinstance(y, bool) or not isinstance(y, int)):
            raise DesktopControlError("Screen coordinates must be integers.")
        width, height = self.backend.screen_size()
        if not (0 <= x < width and 0 <= y < height):
            raise DesktopControlError("Click coordinates are outside the screen.")
        self.backend.click(x, y)

    def press_key(self, key):
        self._authorize()
        if not isinstance(key, str):
            raise DesktopControlError("Keyboard key must be text.")
        normalized = key.strip().casefold()
        if normalized not in _SAFE_KEYS and normalized not in _SAFE_SHORTCUTS:
            raise DesktopControlError("This keyboard key or shortcut is not allowlisted.")
        self.backend.press_key(normalized)

    def scroll(self, amount):
        self._authorize()
        if isinstance(amount, bool) or not isinstance(amount, int) or not -1000 <= amount <= 1000:
            raise DesktopControlError("Scroll amount must be an integer between -1000 and 1000.")
        self.backend.scroll(amount)

    def type_text(self, value):
        self._authorize()
        if not isinstance(value, str) or not value or len(value) > 4000 or "\x00" in value:
            raise DesktopControlError("Text must be non-empty, at most 4000 characters, and contain no NUL.")
        password_state = self.backend.is_password_field()
        if password_state is None:
            raise DesktopControlError("MANISHA cannot verify whether the focused field is a password field.")
        if password_state is True:
            raise DesktopControlError("Typing into password or credential fields is never allowed.")
        self.backend.type_text(value)


class WindowsDesktopBackend:
    """Lazy Windows adapter using PyAutoGUI and UI Automation password detection."""

    def __init__(self):
        if __import__("sys").platform != "win32":
            raise DesktopControlError("Desktop automation is available only on Windows.")
        try:
            import pyautogui
            from pywinauto import Desktop
        except ImportError as exc:
            raise DesktopControlError(
                "Install MANISHA's Windows desktop automation dependencies first."
            ) from exc
        self._pyautogui = pyautogui
        self._desktop = Desktop

    def screen_size(self):
        size = self._pyautogui.size()
        return int(size.width), int(size.height)

    def click(self, x, y):
        self._pyautogui.click(x=x, y=y)

    def press_key(self, key):
        if "+" in key:
            modifiers, final_key = key.split("+", 1)
            self._pyautogui.hotkey(modifiers, final_key)
        else:
            self._pyautogui.press(key)

    def scroll(self, amount):
        self._pyautogui.scroll(amount)

    def is_password_field(self):
        """Return None rather than guessing if UI Automation cannot inspect focus."""
        try:
            focused = self._desktop(backend="uia").get_active().get_focus()
            value = getattr(focused, "is_password", None)
            if callable(value):
                value = value()
            return value if isinstance(value, bool) else None
        except Exception:
            return None

    def type_text(self, value):
        self._pyautogui.write(value, interval=0.01)
