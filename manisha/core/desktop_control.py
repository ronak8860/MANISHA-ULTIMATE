"""Guarded Windows desktop input primitives for task-scoped MANISHA automation.

The controller is deliberately backend-injected so policy can be tested without
moving a real mouse or typing into the user's desktop.
"""
from __future__ import annotations

import ctypes
import ipaddress
import re
import time
import webbrowser
from ctypes import wintypes
from urllib.parse import urlsplit

from manisha.core.task_session import TaskCancelledError


class DesktopControlError(RuntimeError):
    """Raised when a desktop action is unsafe or unavailable."""


_SAFE_KEYS = {
    "enter", "tab", "shift", "esc", "left", "right", "up", "down",
    "backspace", "delete", "home", "end", "pageup", "pagedown", "space",
    *{f"f{number}" for number in range(1, 13)},
}
_SAFE_SHORTCUTS = {
    "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+y",
    "ctrl+s", "ctrl+f", "ctrl+l", "ctrl+n", "ctrl+o", "ctrl+p",
    "ctrl+home", "ctrl+end", "ctrl+shift+s", "shift+tab",
    "alt+left", "alt+right", "alt+tab", "alt+f4",
    "ctrl+w", "ctrl+t", "ctrl+r", "ctrl+tab", "ctrl+shift+tab",
    "ctrl+shift+t", "ctrl+shift+n", "win+e", "win+d",
}


class DesktopController:
    """Execute bounded mouse/keyboard actions only inside an active task."""

    def __init__(self, backend, *, task_session, full_control_enabled=False,
                 emergency_stopped=False):
        self.backend = backend
        self.task_session = task_session
        self.full_control_enabled = bool(full_control_enabled)
        self.emergency_stopped = bool(emergency_stopped)
        bind_session = getattr(backend, "bind_task_session", None)
        if callable(bind_session):
            bind_session(task_session)
        register_stop = getattr(task_session, "add_stop_callback", None)
        if callable(register_stop):
            register_stop(self._release_inputs)

    def _release_inputs(self):
        """Best-effort release of held inputs when the task authorization ends."""
        release = getattr(self.backend, "release_all_inputs", None)
        if callable(release):
            release()

    def _authorize(self):
        if self.emergency_stopped:
            raise DesktopControlError("Emergency Stop is active.")
        if not self.full_control_enabled:
            raise DesktopControlError("Full Control Mode is not enabled.")
        if self.task_session is None:
            raise DesktopControlError("An active task session is required.")
        cancellation_check = getattr(self.task_session, "raise_if_stopped", None)
        if callable(cancellation_check):
            cancellation_check()
        elif not self.task_session.is_active():
            raise DesktopControlError("An active task session is required.")

    def _screen_bounds(self):
        bounds = getattr(self.backend, "screen_bounds", None)
        if callable(bounds):
            left, top, width, height = bounds()
            if (
                any(isinstance(value, bool) or not isinstance(value, int)
                    for value in (left, top, width, height))
                or width <= 1 or height <= 1
            ):
                raise DesktopControlError("The virtual desktop reported invalid screen bounds.")
            return left, top, width, height
        width, height = self.backend.screen_size()
        return 0, 0, width, height

    def click(self, x, y):
        self._authorize()
        if (isinstance(x, bool) or not isinstance(x, int)
                or isinstance(y, bool) or not isinstance(y, int)):
            raise DesktopControlError("Screen coordinates must be integers.")
        left, top, width, height = self._screen_bounds()
        self._authorize()
        if not (left <= x < left + width and top <= y < top + height):
            raise DesktopControlError("Click coordinates are outside the virtual desktop.")
        self.backend.click(x, y)
        self._authorize()

    def _validate_point(self, x, y):
        if (isinstance(x, bool) or not isinstance(x, int)
                or isinstance(y, bool) or not isinstance(y, int)):
            raise DesktopControlError("Screen coordinates must be integers.")
        left, top, width, height = self._screen_bounds()
        self._authorize()
        if not (left <= x < left + width and top <= y < top + height):
            raise DesktopControlError("Coordinates are outside the virtual desktop.")

    def move_mouse(self, x, y):
        self._authorize()
        self._validate_point(x, y)
        self.backend.move_mouse(x, y)
        self._authorize()

    def double_click(self, x, y):
        self._authorize()
        self._validate_point(x, y)
        self.backend.double_click(x, y)
        self._authorize()

    def drag(self, start_x, start_y, end_x, end_y, *, duration=0.5):
        self._authorize()
        self._validate_point(start_x, start_y)
        self._validate_point(end_x, end_y)
        if (isinstance(duration, bool) or not isinstance(duration, (int, float))
                or not 0.05 <= duration <= 2.0):
            raise DesktopControlError("Drag duration must be between 0.05 and 2 seconds.")
        self.backend.drag(start_x, start_y, end_x, end_y, float(duration))
        self._authorize()

    def list_windows(self, limit=30):
        self._authorize()
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 30:
            raise DesktopControlError("Window listing limit must be between 1 and 30.")
        windows = self.backend.list_windows(limit)
        self._authorize()
        return windows

    def activate_window(self, title):
        self._authorize()
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 160:
            raise DesktopControlError("Window title must be non-empty and at most 160 characters.")
        windows = self.backend.list_windows(30)
        self._authorize()
        matches = [
            item for item in windows
            if item.get("visible") and item.get("enabled")
            and item.get("title", "").casefold() == title.strip().casefold()
        ]
        if len(matches) != 1:
            raise DesktopControlError("Window title must match exactly one visible enabled window.")
        self.backend.activate_window(title.strip())
        self._authorize()

    def press_key(self, key):
        self._authorize()
        if not isinstance(key, str):
            raise DesktopControlError("Keyboard key must be text.")
        normalized = key.strip().casefold()
        if normalized not in _SAFE_KEYS and normalized not in _SAFE_SHORTCUTS:
            raise DesktopControlError("This keyboard key or shortcut is not allowlisted.")
        self.backend.press_key(normalized)
        self._authorize()

    def scroll(self, amount):
        self._authorize()
        if isinstance(amount, bool) or not isinstance(amount, int) or not -1000 <= amount <= 1000:
            raise DesktopControlError("Scroll amount must be an integer between -1000 and 1000.")
        self.backend.scroll(amount)
        self._authorize()

    def type_text(self, value):
        self._authorize()
        if not isinstance(value, str) or not value or len(value) > 4000 or "\x00" in value:
            raise DesktopControlError("Text must be non-empty, at most 4000 characters, and contain no NUL.")
        password_state = self.backend.is_password_field()
        if password_state is None:
            raise DesktopControlError("MANISHA cannot verify whether the focused field is a password field.")
        if password_state is True:
            raise DesktopControlError("Typing into password or credential fields is never allowed.")
        # Chunk long text so a concurrent Emergency Stop can halt further
        # typing promptly. Text already entered cannot be automatically undone.
        for offset in range(0, len(value), 32):
            self._authorize()
            self.backend.type_text(value[offset:offset + 32])
            self._authorize()

    def inspect_controls(self, query=None, limit=40):
        """Read visible UI Automation labels and bounds for the active window."""
        self._authorize()
        if query is not None and (not isinstance(query, str) or len(query) > 120):
            raise DesktopControlError("Control search text must be at most 120 characters.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 40:
            raise DesktopControlError("Control inspection limit must be between 1 and 40.")
        controls = self.backend.inspect_controls(query=query, limit=limit)
        self._authorize()
        return controls

    def click_control(self, name):
        """Click one uniquely named, visible, enabled UI Automation control."""
        self._authorize()
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
            raise DesktopControlError("Control name must be non-empty and at most 120 characters.")
        self.backend.click_control(name.strip())
        self._authorize()

    def operate_control(self, name, operation, value=None):
        """Operate one explicitly grounded ComboBox, CheckBox or RadioButton."""
        self._authorize()
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
            raise DesktopControlError("Control name must be non-empty and at most 120 characters.")
        allowed = {
            "select_option": isinstance(value, str) and bool(value.strip()) and len(value) <= 120,
            "set_checkbox": isinstance(value, bool),
            "select_radio": value is None,
            "set_value": isinstance(value, str) and bool(value) and len(value) <= 4000 and "\x00" not in value,
        }
        if operation not in allowed or not allowed[operation]:
            raise DesktopControlError("This UI Automation control operation is not supported or has invalid input.")
        self.backend.operate_control(name.strip(), operation, value)
        self._authorize()

    def open_url(self, url):
        """Open an explicitly supplied public HTTP(S) URL in the default browser."""
        self._authorize()
        if not isinstance(url, str) or not url or len(url) > 2048 or any(ch.isspace() for ch in url):
            raise DesktopControlError("Browser URL must be a valid public HTTP or HTTPS URL under 2048 characters.")
        try:
            parsed = urlsplit(url)
            host = parsed.hostname
            if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
                raise ValueError("Unsupported URL form.")
            # Normalize IDNs and DNS root dots before checking local
            # suffixes. Percent-encoded hostnames are rejected because
            # browsers may canonicalize them differently from urlsplit.
            if "%" in host:
                raise ValueError("Encoded hostnames are not allowed.")
            try:
                normalized_host = host.encode("idna").decode("ascii").casefold()
            except UnicodeError as exc:
                raise ValueError("Malformed hostname.") from exc
            if normalized_host.endswith(".."):
                raise ValueError("Malformed hostname.")
            if normalized_host.endswith("."):
                normalized_host = normalized_host[:-1]
            if (not normalized_host or normalized_host == "localhost"
                    or normalized_host.endswith((".localhost", ".local", ".internal"))):
                raise ValueError("Local destinations are not allowed.")
            try:
                address = ipaddress.ip_address(normalized_host)
            except ValueError:
                address = None
            if address is not None and not address.is_global:
                raise ValueError("Non-public IP destinations are not allowed.")
            if address is None and re.fullmatch(
                r"(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+)){0,3}",
                normalized_host,
            ):
                # WHATWG URL parsers accept decimal, octal and hexadecimal
                # IPv4 forms that ipaddress intentionally rejects.
                raise ValueError("Non-canonical numeric IP destinations are not allowed.")
        except ValueError as exc:
            raise DesktopControlError("Only public HTTP(S) URLs without embedded credentials are allowed.") from exc
        self.backend.open_url(url)
        self._authorize()




# Native Windows input support, adapted from the documented Win32 SendInput
# approach used by Freefall (MIT; Copyright 2026 Freefall contributors).
# MANISHA keeps its own task authorization, password-field checks and UIA layer.
_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1
_MOUSE_MOVE = 0x0001
_MOUSE_LEFTDOWN = 0x0002
_MOUSE_LEFTUP = 0x0004
_MOUSE_RIGHTUP = 0x0010
_MOUSE_MIDDLEUP = 0x0040
_MOUSE_WHEEL = 0x0800
_MOUSE_ABSOLUTE = 0x8000
_MOUSE_VIRTUALDESK = 0x4000
_KEY_EXTENDED = 0x0001
_KEY_UP = 0x0002
_KEY_UNICODE = 0x0004
_WHEEL_DELTA = 120
_VIRTUAL_SCREEN = (76, 77, 78, 79)
_INPUT_TAG = 0x05C7D1FE  # FreeFall OUR_TAG; ignored by the user-input takeover hooks.

class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]

class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]

class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]

class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]

class _INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

def normalize_absolute(x, y, left, top, width, height):
    """Map physical virtual-desktop pixels to Win32 absolute 0..65535."""
    if width <= 1 or height <= 1:
        raise ValueError("Virtual desktop dimensions must be greater than one pixel.")
    px = round((x - left) * 65535 / (width - 1))
    py = round((y - top) * 65535 / (height - 1))
    return max(0, min(65535, px)), max(0, min(65535, py))

_KEY_VKS = {
    **{chr(code).lower(): code for code in range(ord("A"), ord("Z") + 1)},
    **{str(code): ord(str(code)) for code in range(10)},
    "enter": 0x0D, "tab": 0x09, "space": 0x20, "backspace": 0x08,
    "delete": 0x2E, "esc": 0x1B, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26,
    "right": 0x27, "down": 0x28, "shift": 0x10, "ctrl": 0x11,
    "alt": 0x12, "win": 0x5B,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
}
_EXTENDED_VKS = {0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x5B, 0x5C}

def _keyboard_input(vk=0, scan=0, flags=0):
    event = _INPUT()
    event.type = _INPUT_KEYBOARD
    event.ki = _KEYBDINPUT(vk, scan, flags, 0, _INPUT_TAG)
    return event

def _mouse_input(flags, dx=0, dy=0, data=0):
    event = _INPUT()
    event.type = _INPUT_MOUSE
    event.mi = _MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, _INPUT_TAG)
    return event

class WindowsDesktopBackend:
    """Lazy Windows adapter using PyAutoGUI and UI Automation password detection."""

    def __init__(self):
        if __import__("sys").platform != "win32":
            raise DesktopControlError("Desktop automation is available only on Windows.")
        # FreeFall's tested SendInput backend sets per-monitor DPI awareness before
        # any screen library is initialized. MANISHA retains its own policy/UIA layer.
        from manisha.core.freefall_adapter import FreeFallInputAdapter
        self._input_adapter = FreeFallInputAdapter()
        try:
            import pyautogui
            from pywinauto import Desktop
        except ImportError as exc:
            raise DesktopControlError(
                "Install MANISHA's Windows desktop automation dependencies first."
            ) from exc
        self._pyautogui = pyautogui
        self._desktop = Desktop
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
        self._user32.SendInput.restype = wintypes.UINT
        self._user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        self._user32.GetSystemMetrics.restype = ctypes.c_int

    def _send_mouse_events(self, *events, check_task=True):
        if not events:
            return
        if check_task:
            self._raise_if_task_stopped()
        batch = (_INPUT * len(events))(*events)
        sent = self._user32.SendInput(len(events), batch, ctypes.sizeof(_INPUT))
        if sent != len(events):
            error = ctypes.get_last_error()
            raise DesktopControlError(
                "Windows accepted only part of a desktop input batch; remaining input was not sent."
            ) from OSError(error, "SendInput failed")
        if check_task:
            self._raise_if_task_stopped()

    def _absolute_move_event(self, x, y):
        left, top, width, height = (
            self._user32.GetSystemMetrics(index) for index in _VIRTUAL_SCREEN
        )
        if width <= 1 or height <= 1:
            raise DesktopControlError("Windows did not report valid virtual desktop dimensions.")
        try:
            px, py = normalize_absolute(x, y, left, top, width, height)
        except ValueError as exc:
            raise DesktopControlError("Windows virtual desktop dimensions are invalid.") from exc
        return _mouse_input(
            _MOUSE_MOVE | _MOUSE_ABSOLUTE | _MOUSE_VIRTUALDESK, px, py
        )

    def screen_size(self):
        self._raise_if_task_stopped()
        size = self._pyautogui.size()
        self._raise_if_task_stopped()
        return int(size.width), int(size.height)

    def screen_bounds(self):
        """Physical-pixel bounds for the complete Windows virtual desktop."""
        self._raise_if_task_stopped()
        adapter = getattr(self, "_input_adapter", None)
        input_backend = getattr(adapter, "backend", None)
        bounds = getattr(input_backend, "_virtual_screen", None)
        if callable(bounds):
            result = bounds()
            self._raise_if_task_stopped()
            return tuple(int(value) for value in result)
        width, height = self.screen_size()
        return 0, 0, width, height

    def click(self, x, y):
        adapter = getattr(self, "_input_adapter", None)
        if adapter is not None:
            adapter.click(x, y)
            self._raise_if_task_stopped()
            return
        self._raise_if_task_stopped()
        try:
            self._send_mouse_events(
                self._absolute_move_event(x, y),
                _mouse_input(_MOUSE_LEFTDOWN),
                _mouse_input(_MOUSE_LEFTUP),
            )
            self._raise_if_task_stopped()
        except Exception:
            self.release_all_inputs()
            raise

    def press_key(self, key):
        adapter = getattr(self, "_input_adapter", None)
        if adapter is not None:
            adapter.press_key(key)
            self._raise_if_task_stopped()
            return
        self._raise_if_task_stopped()
        parts = key.split("+")
        try:
            virtual_keys = [_KEY_VKS[part] for part in parts]
        except KeyError as exc:
            raise DesktopControlError("Unsupported Windows key in the approved shortcut.") from exc
        events = []
        for vk in virtual_keys:
            flags = _KEY_EXTENDED if vk in _EXTENDED_VKS else 0
            events.append(_keyboard_input(vk=vk, flags=flags))
        for vk in reversed(virtual_keys):
            flags = _KEY_UP | (_KEY_EXTENDED if vk in _EXTENDED_VKS else 0)
            events.append(_keyboard_input(vk=vk, flags=flags))
        try:
            self._send_mouse_events(*events)
            self._raise_if_task_stopped()
        except Exception:
            self.release_all_inputs()
            raise

    def move_mouse(self, x, y):
        adapter = getattr(self, "_input_adapter", None)
        if adapter is not None:
            adapter.move_mouse(x, y)
            self._raise_if_task_stopped()
            return
        self._raise_if_task_stopped()
        self._send_mouse_events(self._absolute_move_event(x, y))
        self._raise_if_task_stopped()

    def double_click(self, x, y):
        adapter = getattr(self, "_input_adapter", None)
        if adapter is not None:
            adapter.double_click(x, y)
            self._raise_if_task_stopped()
            return
        self._raise_if_task_stopped()
        try:
            self._send_mouse_events(
                self._absolute_move_event(x, y),
                _mouse_input(_MOUSE_LEFTDOWN),
                _mouse_input(_MOUSE_LEFTUP),
            )
            time.sleep(0.08)
            self._raise_if_task_stopped()
            self._send_mouse_events(
                _mouse_input(_MOUSE_LEFTDOWN),
                _mouse_input(_MOUSE_LEFTUP),
            )
            self._raise_if_task_stopped()
        except Exception:
            self.release_all_inputs()
            raise

    def bind_task_session(self, task_session):
        """Attach task cancellation and listen-only manual-takeover hooks."""
        self._task_session = task_session
        adapter = getattr(self, "_input_adapter", None)
        if adapter is not None:
            adapter.bind_task_session(task_session)
        if __import__("sys").platform == "win32":
            previous = getattr(self, "_input_monitor", None)
            if previous is not None:
                previous.stop()
            from manisha.core.freefall_input_monitor import WindowsInputMonitor
            monitor = WindowsInputMonitor(task_session)
            try:
                monitor.start()
            except Exception as exc:
                if adapter is not None:
                    adapter.release_all_inputs()
                raise DesktopControlError(
                    "MANISHA could not start its Windows user-input takeover monitor; "
                    "desktop actions are blocked until monitoring is available."
                ) from exc
            self._input_monitor = monitor
            register_stop = getattr(task_session, "add_stop_callback", None)
            if callable(register_stop):
                register_stop(monitor.stop)

    def _raise_if_task_stopped(self):
        session = getattr(self, "_task_session", None)
        check = getattr(session, "raise_if_stopped", None)
        if callable(check):
            check()
        elif session is not None and not session.is_active():
            raise DesktopControlError("The desktop task has been stopped.")

    def drag(self, start_x, start_y, end_x, end_y, duration):
        adapter = getattr(self, "_input_adapter", None)
        if adapter is not None:
            adapter.drag(start_x, start_y, end_x, end_y, duration)
            self._raise_if_task_stopped()
            return
        steps = max(1, min(100, int(duration / 0.02) + 1))
        self._raise_if_task_stopped()
        started = time.monotonic()
        self._send_mouse_events(self._absolute_move_event(start_x, start_y), _mouse_input(_MOUSE_LEFTDOWN))
        try:
            for step in range(1, steps + 1):
                self._raise_if_task_stopped()
                fraction = step / steps
                x = round(start_x + (end_x - start_x) * fraction)
                y = round(start_y + (end_y - start_y) * fraction)
                self._send_mouse_events(self._absolute_move_event(x, y))
                session = getattr(self, "_task_session", None)
                wait_for_stop = getattr(session, "wait_for_stop", None)
                remaining = started + duration * fraction - time.monotonic()
                if remaining > 0:
                    if callable(wait_for_stop):
                        if wait_for_stop(timeout=min(0.02, remaining)):
                            self._raise_if_task_stopped()
                    else:
                        time.sleep(min(0.02, remaining))
                self._raise_if_task_stopped()
        finally:
            self._send_mouse_events(_mouse_input(_MOUSE_LEFTUP), check_task=False)

    def list_windows(self, limit=30):
        try:
            result = []
            for window in self._desktop(backend="uia").windows():
                self._raise_if_task_stopped()
                try:
                    title = (window.window_text() or "").strip()
                    self._raise_if_task_stopped()
                    if not title:
                        continue
                    visible = window.is_visible()
                    self._raise_if_task_stopped()
                    if not visible:
                        continue
                    enabled = bool(window.is_enabled())
                    self._raise_if_task_stopped()
                    result.append({"title": title[:160], "visible": True,
                                   "enabled": enabled})
                    if len(result) >= limit:
                        break
                except TaskCancelledError:
                    raise
                except Exception:
                    continue
            self._raise_if_task_stopped()
            return result
        except TaskCancelledError:
            raise
        except Exception as exc:
            raise DesktopControlError("Could not list visible Windows applications.") from exc

    def activate_window(self, title):
        try:
            matches = []
            for window in self._desktop(backend="uia").windows():
                self._raise_if_task_stopped()
                try:
                    window_title = (window.window_text() or "").strip().casefold()
                    self._raise_if_task_stopped()
                    visible = window.is_visible()
                    self._raise_if_task_stopped()
                    enabled = window.is_enabled()
                    self._raise_if_task_stopped()
                    if window_title == title.casefold() and visible and enabled:
                        matches.append(window)
                except TaskCancelledError:
                    raise
                except Exception:
                    continue
            self._raise_if_task_stopped()
            if len(matches) != 1:
                raise DesktopControlError("Window title changed or became ambiguous before activation.")
            self._raise_if_task_stopped()
            from manisha.core.openultron_uia import focus_window
            if not focus_window(int(matches[0].handle)):
                raise DesktopControlError("Windows did not focus the requested application window.")
            self._raise_if_task_stopped()
            active = self._desktop(backend="uia").get_active()
            self._raise_if_task_stopped()
            if (active.window_text() or "").strip().casefold() != title.casefold():
                raise DesktopControlError("Windows did not confirm the requested active window.")
        except (DesktopControlError, TaskCancelledError):
            raise
        except Exception as exc:
            raise DesktopControlError("Could not activate the selected application window.") from exc

    def scroll(self, amount):
        adapter = getattr(self, "_input_adapter", None)
        if adapter is not None:
            adapter.scroll(amount)
            self._raise_if_task_stopped()
            return
        remaining = amount
        while remaining:
            self._raise_if_task_stopped()
            chunk = max(-10, min(10, remaining))
            wheel_data = ctypes.c_uint32(chunk * _WHEEL_DELTA).value
            self._send_mouse_events(_mouse_input(_MOUSE_WHEEL, data=wheel_data))
            remaining -= chunk
            if remaining:
                session = getattr(self, "_task_session", None)
                wait_for_stop = getattr(session, "wait_for_stop", None)
                if callable(wait_for_stop) and wait_for_stop(timeout=0.02):
                    self._raise_if_task_stopped()
        self._raise_if_task_stopped()

    def release_all_inputs(self):
        adapter = getattr(self, "_input_adapter", None)
        if adapter is not None:
            adapter.release_all_inputs()
            return
        if hasattr(self, "_user32"):
            release_events = []
            for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C, 0x0D, 0x09, 0x1B, 0x20, 0x08, 0x2E):
                flags = _KEY_UP | (_KEY_EXTENDED if vk in _EXTENDED_VKS else 0)
                release_events.append(_keyboard_input(vk=vk, flags=flags))
            release_events.extend([
                _mouse_input(_MOUSE_LEFTUP), _mouse_input(_MOUSE_RIGHTUP),
                _mouse_input(_MOUSE_MIDDLEUP),
            ])
            try:
                self._send_mouse_events(*release_events, check_task=False)
            except Exception:
                pass
        # Retain the established best-effort PyAutoGUI cleanup as a second path.
        for key in (
            "ctrl", "ctrlleft", "ctrlright", "alt", "altleft", "altright",
            "shift", "shiftleft", "shiftright", "win", "winleft", "winright",
            "enter", "tab", "esc", "space", "backspace", "delete",
            "home", "end", "pageup", "pagedown", "left", "right", "up", "down",
        ):
            try:
                self._pyautogui.keyUp(key)
            except Exception:
                continue
        for button in ("left", "middle", "right"):
            try:
                self._pyautogui.mouseUp(button=button)
            except Exception:
                continue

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
        adapter = getattr(self, "_input_adapter", None)
        if adapter is not None:
            adapter.type_text(value)
            self._raise_if_task_stopped()
            return
        self._raise_if_task_stopped()
        if not isinstance(value, str):
            raise DesktopControlError("Text must be Unicode text.")
        session = getattr(self, "_task_session", None)
        wait_for_stop = getattr(session, "wait_for_stop", None)
        for character in value:
            self._raise_if_task_stopped()
            encoded = character.encode("utf-16-le", errors="surrogatepass")
            events = []
            for offset in range(0, len(encoded), 2):
                unit = int.from_bytes(encoded[offset:offset + 2], "little")
                events.append(_keyboard_input(scan=unit, flags=_KEY_UNICODE))
                events.append(_keyboard_input(scan=unit, flags=_KEY_UNICODE | _KEY_UP))
            try:
                self._send_mouse_events(*events)
            except Exception:
                self.release_all_inputs()
                raise
            if wait_for_stop is not None:
                if wait_for_stop(timeout=0.015):
                    self._raise_if_task_stopped()
            else:
                time.sleep(0.015)
        self._raise_if_task_stopped()

    def _active_controls(self):
        """Return active-window controls with UIA labels and safe geometry only."""
        try:
            window = self._desktop(backend="uia").get_active()
            self._raise_if_task_stopped()
            controls = [window] + window.descendants()
            self._raise_if_task_stopped()
            result = []
            for control in controls:
                self._raise_if_task_stopped()
                try:
                    info = control.element_info
                    self._raise_if_task_stopped()
                    name = (info.name or "").strip()
                    visible = control.is_visible()
                    self._raise_if_task_stopped()
                    if not name or not visible:
                        continue
                    rect = control.rectangle()
                    self._raise_if_task_stopped()
                    left, top, right, bottom = int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
                    if right <= left or bottom <= top:
                        continue
                    enabled = bool(control.is_enabled())
                    self._raise_if_task_stopped()
                    result.append({
                        "name": name[:160],
                        "control_type": str(info.control_type or "Unknown")[:40],
                        "rect": [left, top, right, bottom],
                        "visible": True,
                        "enabled": enabled,
                    })
                except TaskCancelledError:
                    raise
                except Exception:
                    continue
            self._raise_if_task_stopped()
            return result, controls
        except TaskCancelledError:
            raise
        except Exception as exc:
            raise DesktopControlError("Could not inspect the active window with Windows UI Automation.") from exc

    def inspect_controls(self, query=None, limit=40):
        self._raise_if_task_stopped()
        try:
            # OpenUltron's cached raw-view UIA snapshot is faster and exposes
            # browser chrome/controls that the ordinary control view can hide.
            from manisha.core.openultron_uia import inspect_controls
            result = inspect_controls(query=query, limit=limit)
            self._raise_if_task_stopped()
            if result:
                return result
        except TaskCancelledError:
            raise
        except Exception:
            # Keep MANISHA's existing pywinauto UIA path as a safe fallback.
            self._raise_if_task_stopped()
        result, _ = self._active_controls()
        if query:
            needle = query.casefold().strip()
            result = [item for item in result if needle in item["name"].casefold()]
        self._raise_if_task_stopped()
        return result[:limit]

    def click_control(self, name):
        self._raise_if_task_stopped()
        try:
            # Use the same foreground window and cached raw-view snapshot that
            # OpenUltron exposes; click its verified screen rectangle through
            # FreeFall's native input backend.
            from manisha.core.openultron_uia import inspect_controls
            visible = inspect_controls(query=name, limit=40)
            matches = [
                item for item in visible
                if item["name"].casefold() == name.casefold()
            ]
            if len(matches) == 1:
                target = matches[0]
                if not target["visible"] or not target["enabled"]:
                    raise DesktopControlError("Control is not visible and enabled.")
                self.click(int(target["x"]), int(target["y"]))
                return
        except TaskCancelledError:
            raise
        except DesktopControlError:
            raise
        except Exception:
            # Preserve the existing pywinauto route if the optional UIA cache
            # cannot inspect this particular application.
            self._raise_if_task_stopped()
        result, _ = self._active_controls()
        matches = [
            item for item in result
            if item["name"].casefold() == name.casefold()
        ]
        if len(matches) != 1:
            raise DesktopControlError("Control name is missing or ambiguous in the active window.")
        item = matches[0]
        if not item["visible"] or not item["enabled"]:
            raise DesktopControlError("Control is not visible and enabled.")
        self._raise_if_task_stopped()
        try:
            window = self._desktop(backend="uia").get_active()
            live = []
            for control in [window] + window.descendants():
                self._raise_if_task_stopped()
                try:
                    control_name = (control.element_info.name or "").strip()
                    self._raise_if_task_stopped()
                    visible = control.is_visible()
                    self._raise_if_task_stopped()
                    enabled = control.is_enabled()
                    self._raise_if_task_stopped()
                    if control_name.casefold() == name.casefold() and visible and enabled:
                        live.append(control)
                except TaskCancelledError:
                    raise
                except Exception:
                    continue
            if len(live) != 1:
                raise DesktopControlError("Control changed or became ambiguous before clicking.")
            self._raise_if_task_stopped()
            live[0].click_input()
            self._raise_if_task_stopped()
        except (DesktopControlError, TaskCancelledError):
            raise
        except Exception as exc:
            raise DesktopControlError("Could not click the selected UI Automation control.") from exc

    def operate_control(self, name, operation, value=None):
        """Use UIA control patterns; never fall back to blind coordinate clicks."""
        _, controls = self._active_controls()
        matches = []
        for control in controls:
            self._raise_if_task_stopped()
            try:
                info = control.element_info
                self._raise_if_task_stopped()
                control_name = (info.name or "").strip()
                visible = control.is_visible()
                self._raise_if_task_stopped()
                enabled = control.is_enabled()
                self._raise_if_task_stopped()
                if control_name.casefold() == name.casefold() and visible and enabled:
                    matches.append(control)
            except TaskCancelledError:
                raise
            except Exception:
                continue
        if len(matches) != 1:
            raise DesktopControlError("Control changed or became ambiguous before operating.")
        self._raise_if_task_stopped()
        control = matches[0]
        control_type = str(control.element_info.control_type or "").casefold()
        try:
            if operation == "select_option" and control_type == "combobox":
                control.select(value)
                self._raise_if_task_stopped()
                selected = control.selected_text()
                self._raise_if_task_stopped()
                if isinstance(selected, (list, tuple)):
                    selected = selected[0] if len(selected) == 1 else None
                if selected != value:
                    raise DesktopControlError("The dropdown did not confirm the requested option.")
            elif operation == "set_checkbox" and control_type == "checkbox":
                current = control.get_toggle_state()
                self._raise_if_task_stopped()
                if current not in (0, 1):
                    raise DesktopControlError("This checkbox has an unsupported or indeterminate state.")
                if bool(current) != value:
                    control.toggle()
                    self._raise_if_task_stopped()
                confirmed_state = control.get_toggle_state()
                self._raise_if_task_stopped()
                if confirmed_state != int(value):
                    raise DesktopControlError("The checkbox state could not be verified.")
            elif operation == "select_radio" and control_type == "radiobutton":
                control.select()
                self._raise_if_task_stopped()
                selected = getattr(control, "is_selected", None)
                if callable(selected):
                    selected = selected()
                self._raise_if_task_stopped()
                if selected is not True:
                    try:
                        selected = control.get_toggle_state() == 1
                        self._raise_if_task_stopped()
                    except TaskCancelledError:
                        raise
                    except Exception:
                        selected = False
                if not selected:
                    raise DesktopControlError("The radio selection could not be verified.")
            elif operation == "set_value" and control_type == "edit":
                password = getattr(control, "is_password", None)
                if callable(password):
                    password = password()
                self._raise_if_task_stopped()
                if password is not False:
                    raise DesktopControlError("MANISHA cannot verify this is a non-password field.")
                control.set_edit_text(value)
                self._raise_if_task_stopped()
                confirmed_value = control.window_text()
                self._raise_if_task_stopped()
                if confirmed_value != value:
                    raise DesktopControlError("The field did not confirm the requested value.")
            else:
                raise DesktopControlError("The requested operation does not match the UI Automation control type.")
        except (DesktopControlError, TaskCancelledError):
            raise
        except Exception as exc:
            raise DesktopControlError("Windows UI Automation could not complete and verify the requested control operation.") from exc

    def open_url(self, url):
        self._raise_if_task_stopped()
        try:
            opened = webbrowser.open(url, new=2, autoraise=True)
        except Exception as exc:
            raise DesktopControlError("Could not open the URL in the default browser.") from exc
        if not opened:
            raise DesktopControlError("The default browser did not accept the URL.")
        self._raise_if_task_stopped()
