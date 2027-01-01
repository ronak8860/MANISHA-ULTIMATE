import pytest

from manisha.core.desktop_control import DesktopControlError, DesktopController, WindowsDesktopBackend
from manisha.core.task_session import TaskCancelledError, TaskSession


def make_backend(pyautogui, session=None):
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._pyautogui = pyautogui
    # Unit tests exercise backend behavior without installing real OS hooks.
    backend._task_session = session
    return backend


def test_windows_backend_delegates_input_actions_to_freefall_adapter():
    calls = []

    class Adapter:
        def click(self, *args): calls.append(("click", *args))
        def press_key(self, *args): calls.append(("press_key", *args))
        def move_mouse(self, *args): calls.append(("move_mouse", *args))
        def double_click(self, *args): calls.append(("double_click", *args))
        def drag(self, *args): calls.append(("drag", *args))
        def scroll(self, *args): calls.append(("scroll", *args))
        def type_text(self, *args): calls.append(("type_text", *args))
        def release_all_inputs(self): calls.append(("release_all_inputs",))

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._input_adapter = Adapter()
    backend._task_session = TaskSession()
    backend.screen_bounds = lambda: (0, 0, 100, 100)
    backend.click(10, 20)
    backend.press_key("ctrl+s")
    backend.move_mouse(30, 40)
    backend.double_click(50, 60)
    backend.drag(1, 2, 3, 4, 0.5)
    backend.scroll(-2)
    backend.type_text("hello")
    backend.release_all_inputs()
    assert calls == [
        ("click", 10, 20),
        ("press_key", "ctrl+s"),
        ("move_mouse", 30, 40),
        ("double_click", 50, 60),
        ("drag", 1, 2, 3, 4, 0.5),
        ("scroll", -2),
        ("type_text", "hello"),
        ("release_all_inputs",),
    ]


def test_active_control_scan_stops_immediately_after_visibility_check(monkeypatch):
    monkeypatch.setattr("manisha.core.openultron_uia.inspect_controls", lambda query=None, limit=40: [])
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


def test_active_control_scan_stops_immediately_after_bounds_read(monkeypatch):
    monkeypatch.setattr("manisha.core.openultron_uia.inspect_controls", lambda query=None, limit=40: [])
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


def test_active_control_scan_checks_stop_after_descendant_enumeration(monkeypatch):
    monkeypatch.setattr("manisha.core.openultron_uia.inspect_controls", lambda query=None, limit=40: [])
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


def test_controller_click_rechecks_authorization_after_screen_size_lookup():
    session = TaskSession()
    calls = []

    class Backend:
        def screen_size(self):
            session.stop("emergency_stop")
            return 100, 100
        def click(self, *args):
            calls.append("click")

    controller = __import__(
        "manisha.core.desktop_control", fromlist=["DesktopController"]
    ).DesktopController(Backend(), task_session=session, full_control_enabled=True)
    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        controller.click(10, 10)
    assert calls == []


@pytest.mark.parametrize("method,args", [
    ("move_mouse", (10, 10)),
    ("double_click", (10, 10)),
    ("drag", (0, 0, 10, 10)),
])
def test_coordinate_actions_recheck_authorization_after_screen_size_lookup(method, args):
    session = TaskSession()
    calls = []

    class Backend:
        screen_bounds = None

        def bind_task_session(self, task_session):
            calls.append("bind_task_session")
        def release_all_inputs(self):
            calls.append("release_all_inputs")
        def screen_size(self):
            session.stop("user_cancelled")
            return 100, 100
        def __getattr__(self, name):
            return lambda *args, **kwargs: calls.append(name)

    from manisha.core.desktop_control import DesktopController
    controller = DesktopController(Backend(), task_session=session, full_control_enabled=True)
    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        getattr(controller, method)(*args)
    assert calls == ["bind_task_session", "release_all_inputs"]


def test_activate_window_rechecks_authorization_after_window_listing():
    session = TaskSession()
    calls = []

    class Backend:
        def list_windows(self, limit):
            session.stop("emergency_stop")
            return [{"title": "Notepad", "visible": True, "enabled": True}]
        def activate_window(self, title):
            calls.append(title)

    from manisha.core.desktop_control import DesktopController
    controller = DesktopController(Backend(), task_session=session, full_control_enabled=True)
    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        controller.activate_window("Notepad")
    assert calls == []


def test_windows_backend_screen_size_checks_stop_before_device_query():
    session = TaskSession()
    session.stop("user_cancelled")
    calls = []

    class Device:
        def size(self):
            calls.append("size")
            return type("Size", (), {"width": 100, "height": 100})()

    backend = make_backend(Device(), session)
    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        backend.screen_size()
    assert calls == []


def test_windows_backend_screen_size_checks_stop_after_device_query():
    session = TaskSession()
    calls = []

    class Device:
        def size(self):
            calls.append("size")
            session.stop("emergency_stop")
            return type("Size", (), {"width": 100, "height": 100})()

    backend = make_backend(Device(), session)
    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.screen_size()
    assert calls == ["size"]


def test_window_listing_stops_after_title_read_before_visibility_check():
    session = TaskSession()
    calls = []

    class Window:
        def window_text(self):
            session.stop("emergency_stop")
            return "Notepad"
        def is_visible(self):
            calls.append("visible")
            return True

    backend = make_backend(object(), session)
    backend._desktop = lambda backend: type(
        "Desktop", (), {"windows": lambda self: [Window()]}
    )()
    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.list_windows()
    assert calls == []


def test_window_listing_stops_after_visibility_check_before_enabled_check():
    session = TaskSession()
    calls = []

    class Window:
        def window_text(self):
            return "Notepad"
        def is_visible(self):
            session.stop("user_cancelled")
            return True
        def is_enabled(self):
            calls.append("enabled")
            return True

    backend = make_backend(object(), session)
    backend._desktop = lambda backend: type(
        "Desktop", (), {"windows": lambda self: [Window()]}
    )()
    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        backend.list_windows()
    assert calls == []


def test_window_activation_stops_after_title_read_before_visibility_check():
    session = TaskSession()
    calls = []

    class Window:
        def window_text(self):
            session.stop("emergency_stop")
            return "Notepad"
        def is_visible(self):
            calls.append("visible")
            return True

    backend = make_backend(object(), session)
    backend._desktop = lambda backend: type(
        "Desktop", (), {"windows": lambda self: [Window()]}
    )()
    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.activate_window("Notepad")
    assert calls == []


def test_window_activation_stops_after_visibility_check_before_enabled_check():
    session = TaskSession()
    calls = []

    class Window:
        def window_text(self):
            return "Notepad"
        def is_visible(self):
            session.stop("user_cancelled")
            return True
        def is_enabled(self):
            calls.append("enabled")
            return True

    backend = make_backend(object(), session)
    backend._desktop = lambda backend: type(
        "Desktop", (), {"windows": lambda self: [Window()]}
    )()
    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        backend.activate_window("Notepad")
    assert calls == []



def test_openultron_ui_automation_control_is_clicked_through_freefall_adapter(monkeypatch):
    calls = []

    class Adapter:
        def click(self, x, y):
            calls.append(("click", x, y))

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._input_adapter = Adapter()
    backend._task_session = TaskSession()
    backend.screen_bounds = lambda: (0, 0, 200, 100)
    monkeypatch.setattr(
        "manisha.core.openultron_uia.inspect_controls",
        lambda query, limit: [{
            "name": "Save", "control_type": "Button", "x": 75, "y": 35,
            "visible": True, "enabled": True, "is_password": False,
        }],
    )
    backend.click_control("Save")
    assert calls == [("click", 75, 35)]


def test_windows_backend_uses_freefall_physical_virtual_screen_bounds():
    class InputBackend:
        def _virtual_screen(self):
            return (-1920, 0, 3840, 1080)

    class Adapter:
        backend = InputBackend()

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._input_adapter = Adapter()
    backend._task_session = TaskSession()
    assert backend.screen_bounds() == (-1920, 0, 3840, 1080)



def test_backend_binds_manual_takeover_monitor_to_task_session(monkeypatch):
    import sys

    calls = []

    class Adapter:
        def bind_task_session(self, session):
            calls.append(("bind", session))
        def release_all_inputs(self):
            calls.append(("release",))

    class Monitor:
        def __init__(self, session):
            self.session = session
        def start(self):
            calls.append(("start", self.session))
            return self
        def stop(self):
            calls.append(("stop",))

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        "manisha.core.freefall_input_monitor.WindowsInputMonitor", Monitor
    )
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._input_adapter = Adapter()
    backend._input_monitor = None
    session = TaskSession()
    DesktopController(backend, task_session=session, full_control_enabled=True)
    session.stop("user_input_takeover")
    assert calls == [("bind", session), ("start", session), ("stop",), ("release",)]


def test_backend_fails_closed_if_manual_takeover_monitor_cannot_start(monkeypatch):
    import sys

    calls = []

    class Adapter:
        def bind_task_session(self, session):
            pass
        def release_all_inputs(self):
            calls.append("release")

    class BrokenMonitor:
        def __init__(self, session):
            self.session = session
        def start(self):
            raise RuntimeError("hook installation failed")
        def stop(self):
            calls.append("stop")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        "manisha.core.freefall_input_monitor.WindowsInputMonitor", BrokenMonitor
    )
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._input_adapter = Adapter()
    backend._input_monitor = None
    with pytest.raises(DesktopControlError, match="takeover monitor"):
        backend.bind_task_session(TaskSession())
    assert calls == ["release"]



def test_window_close_rechecks_task_stop_before_wm_close():
    session = TaskSession()
    calls = []

    class Window:
        def window_text(self):
            return "Notepad"
        def is_visible(self):
            return True
        def is_enabled(self):
            session.stop("user_input_takeover")
            return True
        def close(self):
            calls.append("close")

    backend = make_backend(object(), session)
    backend._desktop = lambda backend: type(
        "Desktop", (), {"windows": lambda self: [Window()]}
    )()
    with pytest.raises(TaskCancelledError, match="user_input_takeover"):
        backend.close_window("Notepad")
    assert calls == []



def test_openultron_ui_automation_click_rejects_coordinates_outside_virtual_desktop(monkeypatch):
    calls = []

    class Adapter:
        def click(self, x, y):
            calls.append((x, y))

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._input_adapter = Adapter()
    backend._task_session = TaskSession()
    backend.screen_bounds = lambda: (0, 0, 100, 100)
    monkeypatch.setattr(
        "manisha.core.openultron_uia.inspect_controls",
        lambda query, limit: [{
            "name": "Offscreen", "control_type": "Button", "x": 500, "y": 500,
            "visible": True, "enabled": True, "is_password": False,
        }],
    )
    with pytest.raises(DesktopControlError, match="outside"):
        backend.click_control("Offscreen")
    assert calls == []
