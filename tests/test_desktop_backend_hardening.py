import pytest

from manisha.core.desktop_control import DesktopControlError, WindowsDesktopBackend
from manisha.core.task_session import TaskCancelledError, TaskSession


def make_backend(pyautogui, session=None):
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._pyautogui = pyautogui
    if session is not None:
        backend.bind_task_session(session)
    return backend


def test_successful_drag_reports_mouse_release_failure():
    class Device:
        def moveTo(self, **kwargs):
            pass
        def mouseDown(self, button):
            pass
        def mouseUp(self, button):
            raise RuntimeError("release failed")

    with pytest.raises(DesktopControlError, match="release"):
        make_backend(Device()).drag(0, 0, 20, 20, 0.05)


def test_drag_preserves_primary_device_error_when_release_also_fails():
    class Device:
        def moveTo(self, **kwargs):
            pass
        def mouseDown(self, button):
            raise RuntimeError("primary mouse-down failure")
        def mouseUp(self, button):
            raise RuntimeError("secondary release failure")

    with pytest.raises(RuntimeError, match="primary mouse-down failure"):
        make_backend(Device()).drag(0, 0, 20, 20, 0.05)


def test_drag_preserves_emergency_stop_when_release_also_fails():
    session = TaskSession()

    class Device:
        def moveTo(self, **kwargs):
            pass
        def mouseDown(self, button):
            session.stop("emergency_stop")
        def mouseUp(self, button):
            raise RuntimeError("release failed")

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        make_backend(Device(), session).drag(0, 0, 20, 20, 0.05)


def test_drag_attempts_release_if_initial_pointer_move_fails():
    calls = []

    class Device:
        def moveTo(self, **kwargs):
            calls.append("move")
            raise RuntimeError("pointer failed")
        def mouseDown(self, button):
            calls.append("down")
        def mouseUp(self, button):
            calls.append("up")

    with pytest.raises(RuntimeError, match="pointer failed"):
        make_backend(Device()).drag(0, 0, 20, 20, 0.05)
    assert calls == ["move", "up"]


def test_drag_does_not_attempt_release_when_task_was_already_stopped():
    session = TaskSession()
    session.stop("user_cancelled")
    calls = []

    class Device:
        def mouseUp(self, button):
            calls.append("up")

    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        make_backend(Device(), session).drag(0, 0, 20, 20, 0.05)
    assert calls == []


def test_active_control_scan_stops_immediately_after_visibility_check():
    session = TaskSession()
    calls = []

    class Control:
        element_info = type("Info", (), {"name": "Save", "control_type": "Button"})()
        def is_visible(self):
            session.stop("emergency_stop")
            return True
        def rectangle(self):
            calls.append("rectangle")
            return type("Rect", (), {"left": 0, "top": 0, "right": 10, "bottom": 10})()
        def is_enabled(self):
            calls.append("enabled")
            return True

    class Window(Control):
        def descendants(self):
            return []

    backend = make_backend(object(), session)
    backend._desktop = lambda backend: type("Desktop", (), {"get_active": lambda self: Window()})()

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.inspect_controls()
    assert calls == []


def test_active_control_scan_stops_immediately_after_bounds_read():
    session = TaskSession()
    calls = []

    class Control:
        element_info = type("Info", (), {"name": "Save", "control_type": "Button"})()
        def is_visible(self):
            return True
        def rectangle(self):
            session.stop("user_cancelled")
            return type("Rect", (), {"left": 0, "top": 0, "right": 10, "bottom": 10})()
        def is_enabled(self):
            calls.append("enabled")
            return True

    class Window(Control):
        def descendants(self):
            return []

    backend = make_backend(object(), session)
    backend._desktop = lambda backend: type("Desktop", (), {"get_active": lambda self: Window()})()

    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        backend.inspect_controls()
    assert calls == []


def test_control_click_stops_after_visibility_check_before_enabled_check():
    session = TaskSession()
    calls = []

    class Control:
        element_info = type("Info", (), {"name": "Save", "control_type": "Button"})()
        def is_visible(self):
            session.stop("emergency_stop")
            return True
        def is_enabled(self):
            calls.append("enabled")
            return True
        def click_input(self):
            calls.append("click")

    control = Control()
    window = type("Window", (), {"descendants": lambda self: [control]})()
    backend = make_backend(object(), session)
    backend._desktop = lambda backend: type("Desktop", (), {"get_active": lambda self: window})()
    backend._active_controls = lambda: ([{"name": "Save", "visible": True, "enabled": True}], [control])

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.click_control("Save")
    assert calls == []


def test_control_operation_stops_after_visibility_check_before_enabled_check():
    session = TaskSession()
    calls = []

    class Control:
        element_info = type("Info", (), {"name": "Search", "control_type": "Edit"})()
        def is_visible(self):
            session.stop("emergency_stop")
            return True
        def is_enabled(self):
            calls.append("enabled")
            return True
        def set_edit_text(self, value):
            calls.append("set")

    backend = make_backend(object(), session)
    backend._active_controls = lambda: ([], [Control()])

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.operate_control("Search", "set_value", "dispatch")
    assert calls == []


def test_active_control_scan_checks_stop_after_descendant_enumeration():
    session = TaskSession()
    calls = []

    class Window:
        def descendants(self):
            session.stop("user_cancelled")
            calls.append("descendants")
            return []

    backend = make_backend(object(), session)
    backend._desktop = lambda backend: type("Desktop", (), {"get_active": lambda self: Window()})()

    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        backend.inspect_controls()
    assert calls == ["descendants"]
