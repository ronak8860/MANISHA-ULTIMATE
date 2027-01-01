"""MANISHA task-session adapter for the FreeFall MIT-licensed Windows backend.

FreeFall owns the low-level Win32 SendInput implementation. MANISHA owns task
authorization, user intent, password checks, emergency-stop and audit policy.
"""
from __future__ import annotations

import time

from manisha.core.freefall_compat import OSEvent
from manisha.core.freefall_windows import VK_NAMES, WindowsBackend


_KEY_ALIASES = {
    "ctrl": "control",
    "alt": "option",
    "win": "cmd",
    "enter": "return",
    "esc": "escape",
    "delete": "forwarddelete",
    "backspace": "delete",
}


class FreeFallInputAdapter:
    """Translate MANISHA's bounded desktop operations into FreeFall OS events."""

    def __init__(self, backend=None):
        self.backend = backend if backend is not None else WindowsBackend()
        self._task_session = None
        self._held_keys = set()
        self._held_buttons = set()

    def bind_task_session(self, task_session):
        self._task_session = task_session

    def _check(self):
        session = self._task_session
        check = getattr(session, "raise_if_stopped", None)
        if callable(check):
            check()
        elif session is not None and not session.is_active():
            raise RuntimeError("The desktop task has been stopped.")

    def _post(self, event):
        self._check()
        self.backend.post(event)
        self._check()

    def click(self, x, y):
        pressed = False
        try:
            self._check()
            self.backend.post(OSEvent("mouse_down", x=x, y=y, button="left"))
            pressed = True
            self._held_buttons.add("left")
            self._check()
        finally:
            if pressed:
                try:
                    self.backend.post(OSEvent("mouse_up", x=x, y=y, button="left"))
                    self._held_buttons.discard("left")
                except Exception:
                    self.release_all_inputs()
                    raise

    def move_mouse(self, x, y):
        self._post(OSEvent("mouse_move", x=x, y=y))

    def double_click(self, x, y):
        self.click(x, y)
        self._check()
        time.sleep(0.08)
        self.click(x, y)

    def press_key(self, key):
        parts = [_KEY_ALIASES.get(part, part) for part in key.split("+")]
        if not parts or any(part not in VK_NAMES for part in parts):
            raise ValueError("Unsupported key in the approved MANISHA shortcut.")
        pressed = []
        try:
            for part in parts:
                self._check()
                self.backend.post(OSEvent("key_down", key=part))
                pressed.append(part)
                self._held_keys.add(part)
                self._check()
            for part in reversed(pressed):
                self._post(OSEvent("key_up", key=part))
                self._held_keys.discard(part)
                pressed.pop()
        except Exception:
            self.release_all_inputs()
            raise

    def scroll(self, amount):
        remaining = amount
        while remaining:
            self._check()
            chunk = max(-10, min(10, remaining))
            self._post(OSEvent("scroll", dy=chunk))
            remaining -= chunk
            if remaining:
                session = self._task_session
                wait = getattr(session, "wait_for_stop", None)
                if callable(wait):
                    if wait(timeout=0.02):
                        self._check()
                else:
                    time.sleep(0.02)

    def type_text(self, value):
        self._post(OSEvent("unicode", text=value))

    def drag(self, start_x, start_y, end_x, end_y, duration):
        steps = max(1, min(100, int(duration / 0.02) + 1))
        started = time.monotonic()
        pressed = False
        try:
            self._check()
            self.backend.post(OSEvent("mouse_down", x=start_x, y=start_y, button="left"))
            pressed = True
            self._held_buttons.add("left")
            self._check()
            for step in range(1, steps + 1):
                self._check()
                fraction = step / steps
                x = round(start_x + (end_x - start_x) * fraction)
                y = round(start_y + (end_y - start_y) * fraction)
                self._post(OSEvent("mouse_move", x=x, y=y))
                remaining = started + duration * fraction - time.monotonic()
                if remaining > 0:
                    session = self._task_session
                    wait = getattr(session, "wait_for_stop", None)
                    if callable(wait):
                        if wait(timeout=min(0.02, remaining)):
                            self._check()
                    else:
                        time.sleep(min(0.02, remaining))
        finally:
            if pressed:
                try:
                    self.backend.post(
                        OSEvent("mouse_up", x=end_x, y=end_y, button="left")
                    )
                    self._held_buttons.discard("left")
                except Exception:
                    self.release_all_inputs()
                    raise

    def release_all_inputs(self):
        """Release only inputs MANISHA itself may still be holding.

        Do not release keys/buttons physically held by the user during takeover.
        Cleanup deliberately bypasses task cancellation.
        """
        for key in tuple(self._held_keys):
            try:
                self.backend.post(OSEvent("key_up", key=key))
            except Exception:
                continue
            self._held_keys.discard(key)
        for button in tuple(self._held_buttons):
            try:
                self.backend.post(OSEvent("mouse_up", button=button))
            except Exception:
                continue
            self._held_buttons.discard(button)
        held = getattr(self.backend, "_held_vks", None)
        if isinstance(held, set):
            held.clear()
