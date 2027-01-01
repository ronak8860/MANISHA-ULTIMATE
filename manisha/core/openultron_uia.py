"""OpenUltron-derived Windows UI Automation discovery for MANISHA.

The cached raw-view UIA snapshot and foreground-window focus strategy are
adapted from OpenUltron (Apache-2.0). MANISHA retains its own task, permission,
password-field and Emergency Stop enforcement. See third_party/openultron.
"""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from typing import Any, NamedTuple


_CLICKABLE = {
    "ButtonControl", "HyperlinkControl", "MenuItemControl", "TabItemControl",
    "ListItemControl", "CheckBoxControl", "RadioButtonControl", "TreeItemControl",
    "SplitButtonControl", "EditControl", "ComboBoxControl", "DocumentControl",
}
_PROPS = (30005, 30003, 30001, 30022, 30019, 30004, 30010)
_CACHE: dict[int, tuple[float, list[dict[str, Any]]]] = {}
_CACHE_TTL_S = 1.0


class _El(NamedTuple):
    name: str
    type: str
    x: int
    y: int
    password: bool
    enabled: bool
    left: int
    top: int
    right: int
    bottom: int


def control_record(*, name, kind, localized, rect, window_rect,
                   is_password, is_enabled):
    """Convert one cached UIA element into a bounded, screen-visible record."""
    if not isinstance(rect, (tuple, list)) or len(rect) != 4:
        return None
    left, top, right, bottom = (int(value) for value in rect)
    win_left, win_top, win_right, win_bottom = (int(value) for value in window_rect)
    if right <= left or bottom <= top:
        return None
    x, y = (left + right) // 2, (top + bottom) // 2
    if not (win_left <= x <= win_right and win_top <= y <= win_bottom):
        return None
    heading = kind == "TextControl" and localized == "heading"
    generated_media_label = kind == "GroupControl" and localized.casefold() in {"video", "audio"} and bool(name)
    if not name and not heading:
        return None
    if kind not in _CLICKABLE and not heading and not generated_media_label:
        return None
    return {
        "name": str(name or ""),
        "control_type": "Heading" if heading else kind.removesuffix("Control"),
        "x": x, "y": y,
        "left": left, "top": top, "right": right, "bottom": bottom,
        "visible": True,
        "enabled": bool(is_enabled),
        "is_password": is_password if isinstance(is_password, bool) else None if kind == "EditControl" else False,
    }


def _front_window_handle() -> int:
    """Return the foreground application, skipping a MANISHA-owned window."""
    if sys.platform != "win32":
        raise RuntimeError("Windows UI Automation is available only on Windows.")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    fg = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
    if pid.value != kernel32.GetCurrentProcessId():
        return int(fg)
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _param):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if (
            owner.value != kernel32.GetCurrentProcessId()
            and user32.IsWindowVisible(hwnd)
            and not user32.IsIconic(hwnd)
            and user32.GetWindowTextLengthW(hwnd)
            and not (user32.GetWindowLongW(hwnd, -20) & 0x80)
        ):
            found.append(int(hwnd))
            return False
        return True

    user32.EnumWindows(each, 0)
    return found[0] if found else int(fg)


def focus_window(hwnd: int, input_adapter=None) -> bool:
    """Focus a window using OpenUltron's foreground-thread attachment strategy."""
    if sys.platform != "win32":
        raise RuntimeError("Window focus is available only on Windows.")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.SetFocus.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    fg = user32.GetForegroundWindow()
    if fg == hwnd:
        return True
    me = kernel32.GetCurrentThreadId()
    fg_thread = user32.GetWindowThreadProcessId(fg, None)
    target_thread = user32.GetWindowThreadProcessId(hwnd, None)
    attached = {fg_thread, target_thread} - {me}
    for thread_id in attached:
        user32.AttachThreadInput(me, thread_id, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        user32.SetFocus(hwnd)
    finally:
        for thread_id in attached:
            user32.AttachThreadInput(me, thread_id, False)
    time.sleep(0.15)
    if user32.GetForegroundWindow() != hwnd:
        # Use FreeFall's tagged input so the manual-takeover hook recognizes
        # this Alt tap as MANISHA input, not as a real user takeover.
        if input_adapter is None:
            return False
        input_adapter.press_key("alt")
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.15)
    return user32.GetForegroundWindow() == hwnd


def _snapshot(win: Any, *, fresh: bool = False) -> list[dict[str, Any]]:
    """Read a window's on-screen clickable controls in one cached raw-view UIA call."""
    from uiautomation import uiautomation as U

    hwnd, now = int(win.NativeWindowHandle), time.monotonic()
    hit = _CACHE.get(hwnd)
    if hit and not fresh and now - hit[0] < _CACHE_TTL_S:
        return hit[1]
    iu = U._AutomationClient.instance().IUIAutomation
    request = iu.CreateCacheRequest()
    for prop in _PROPS:
        request.AddProperty(prop)
    request.TreeScope = 7
    request.TreeFilter = iu.CreateAndCondition(
        iu.RawViewCondition, iu.CreatePropertyCondition(30022, False)
    )
    box = win.BoundingRectangle
    browser = win.ClassName == "Chrome_WidgetWin_1"
    records: list[dict[str, Any]] = []
    web_records: list[dict[str, Any]] = []
    try:
        stack = [(win.Element.BuildUpdatedCache(request), False)]
        while stack and len(records) + len(web_records) < 400:
            element, in_page = stack.pop()
            kind = U.ControlTypeNames.get(element.CachedControlType, "")
            rect = element.CachedBoundingRectangle
            name = element.CachedName or ""
            localized = element.CachedLocalizedControlType or ""
            on_screen = (
                rect.right > rect.left
                and rect.bottom > rect.top
                and box.left <= (rect.left + rect.right) // 2 <= box.right
                and box.top <= (rect.top + rect.bottom) // 2 <= box.bottom
            )
            in_page = in_page or (kind == "DocumentControl" and on_screen)
            if (
                not name and kind == "GroupControl"
                and ("video" in localized.casefold() or "audio" in localized.casefold())
            ):
                name = localized[:1].upper() + localized[1:]
            record = control_record(
                name=name,
                kind=kind,
                localized=localized,
                rect=(rect.left, rect.top, rect.right, rect.bottom),
                window_rect=(box.left, box.top, box.right, box.bottom),
                is_password=element.CachedIsPassword,
                is_enabled=element.CachedIsEnabled,
            )
            if record is not None and not (browser and kind == "DocumentControl"):
                into = web_records if in_page else records
                if not into or into[-1]["name"] != record["name"]:
                    into.append(record)
                elif record["control_type"] != "Heading":
                    into[-1] = record
            children = element.GetCachedChildren()
            if children:
                stack.extend(
                    (children.GetElement(i), in_page)
                    for i in range(children.Length - 1, -1, -1)
                )
    except Exception:
        # A window can close during traversal; return only the safe partial snapshot.
        pass
    result = web_records + records
    _CACHE[hwnd] = (now, result)
    return result


def inspect_controls(query: str | None = None, limit: int = 40) -> list[dict[str, Any]]:
    """Inspect visible, named controls in the foreground user's desktop window."""
    if sys.platform != "win32":
        raise RuntimeError("Windows UI Automation is available only on Windows.")
    import uiautomation as auto

    hwnd = _front_window_handle()
    if not hwnd:
        return []
    window = auto.ControlFromHandle(hwnd)
    if window is None:
        return []
    records = _snapshot(window, fresh=True)
    if query:
        needle = query.casefold().strip()
        records = [item for item in records if needle in item["name"].casefold()]
    return records[:max(1, min(int(limit), 40))]


def clear_cache() -> None:
    """Clear UIA snapshots after a desktop action that changes the active UI."""
    _CACHE.clear()
