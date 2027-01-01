import os
import sys
from types import SimpleNamespace

import pytest

from manisha.core.task_session import TaskSession
from manisha.core.freefall_input_monitor import WindowsInputMonitor
from manisha.core.freefall_interrupt_win import (
    WM_KEYDOWN, WM_KEYUP, WM_MOUSEMOVE, key_event, mouse_event,
    KBDLLHOOKSTRUCT, MSLLHOOKSTRUCT,
)


def test_key_event_reports_only_key_down_and_preserves_input_tag():
    info = KBDLLHOOKSTRUCT()
    info.vkCode = 0x41
    info.dwExtraInfo = 0x05C7D1FE
    assert key_event(WM_KEYUP, info) is None
    assert key_event(WM_KEYDOWN, info) == ("key_down", 0x41, True)
    info.dwExtraInfo = 0
    assert key_event(WM_KEYDOWN, info) == ("key_down", 0x41, False)


def test_mouse_event_reports_kind_and_agent_tag():
    info = MSLLHOOKSTRUCT()
    info.dwExtraInfo = 0x05C7D1FE
    assert mouse_event(WM_MOUSEMOVE, info) == ("mouse_move", True)
    info.dwExtraInfo = 0
    assert mouse_event(WM_MOUSEMOVE, info) == ("mouse_move", False)
    assert mouse_event(0x0202, info) is None


def test_monitor_ignores_its_own_tagged_input():
    session = TaskSession()
    monitor = WindowsInputMonitor(session)
    monitor.handle("mouse_move", None, True)
    assert session.is_active()


def test_monitor_stops_task_on_real_user_input():
    session = TaskSession()
    monitor = WindowsInputMonitor(session)
    monitor.handle("key_down", 0x41, False)
    assert not session.is_active()
    assert session.stop_reason == "user_input_takeover"


def test_monitor_does_not_stop_an_already_finished_task():
    session = TaskSession()
    session.close()
    monitor = WindowsInputMonitor(session)
    monitor.handle("mouse_move", None, False)
    assert session.stop_reason == "completed"


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("MANISHA_RUN_INTERACTIVE_DESKTOP_TESTS") != "1", reason="requires an interactive Windows desktop and explicit opt-in")
def test_monitor_starts_and_stops_real_hooks():
    session = TaskSession()
    monitor = WindowsInputMonitor(session).start()
    assert monitor.error is None
    monitor.stop()
    session.close()



def test_low_level_hook_structures_match_pointer_width():
    import ctypes

    expected_keyboard = 24 if ctypes.sizeof(ctypes.c_void_p) == 8 else 20
    expected_mouse = 32 if ctypes.sizeof(ctypes.c_void_p) == 8 else 24
    assert ctypes.sizeof(KBDLLHOOKSTRUCT) == expected_keyboard
    assert ctypes.sizeof(MSLLHOOKSTRUCT) == expected_mouse
