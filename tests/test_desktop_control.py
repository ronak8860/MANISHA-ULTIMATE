import pytest

from manisha.core.desktop_control import DesktopControlError, DesktopController


class FakeBackend:
    def __init__(self, size=(1200, 800), password_field=False):
        self.size = size
        self.password_field = password_field
        self.actions = []

    def screen_size(self):
        return self.size

    def click(self, x, y):
        self.actions.append(("click", x, y))

    def move_mouse(self, x, y):
        self.actions.append(("move", x, y))

    def double_click(self, x, y):
        self.actions.append(("double_click", x, y))

    def drag(self, x1, y1, x2, y2, duration):
        self.actions.append(("drag", x1, y1, x2, y2, duration))

    def press_key(self, key):
        self.actions.append(("key", key))

    def scroll(self, amount):
        self.actions.append(("scroll", amount))

    def type_text(self, value):
        self.actions.append(("type", value))

    def is_password_field(self):
        return self.password_field

    def release_all_inputs(self):
        self.actions.append(("release_all_inputs",))


class ActiveSession:
    def is_active(self):
        return True


class StoppedSession:
    def is_active(self):
        return False


def controller(backend=None, **kwargs):
    return DesktopController(
        backend or FakeBackend(), task_session=ActiveSession(),
        full_control_enabled=True, **kwargs
    )


def test_clicks_only_inside_current_screen_bounds():
    backend = FakeBackend()
    desktop = controller(backend)
    desktop.click(1199, 799)
    assert backend.actions == [("click", 1199, 799)]


@pytest.mark.parametrize("x,y", [(-1, 0), (0, -1), (1200, 0), (0, 800)])
def test_rejects_clicks_outside_screen_bounds(x, y):
    backend = FakeBackend()
    with pytest.raises(DesktopControlError):
        controller(backend).click(x, y)
    assert backend.actions == []


def test_rejects_actions_when_full_control_is_disabled():
    backend = FakeBackend()
    desktop = DesktopController(backend, task_session=ActiveSession(),
                                full_control_enabled=False)
    with pytest.raises(DesktopControlError, match="Full Control Mode"):
        desktop.click(10, 10)
    assert backend.actions == []


def test_rejects_actions_after_task_session_is_stopped():
    backend = FakeBackend()
    desktop = DesktopController(backend, task_session=StoppedSession(),
                                full_control_enabled=True)
    with pytest.raises(DesktopControlError, match="active task"):
        desktop.click(10, 10)
    assert backend.actions == []


def test_emergency_stop_blocks_desktop_actions():
    backend = FakeBackend()
    desktop = controller(backend, emergency_stopped=True)
    with pytest.raises(DesktopControlError, match="Emergency Stop"):
        desktop.click(10, 10)
    assert backend.actions == []


def test_allows_broader_productivity_shortcuts_but_blocks_system_escape_shortcuts():
    backend = FakeBackend()
    desktop = controller(backend)
    desktop.press_key("ctrl+c")
    desktop.press_key("ctrl+s")
    desktop.press_key("ctrl+f")
    desktop.press_key("f5")
    assert backend.actions == [("key", "ctrl+c"), ("key", "ctrl+s"), ("key", "ctrl+f"), ("key", "f5")]
    with pytest.raises(DesktopControlError):
        desktop.press_key("win+l")
    with pytest.raises(DesktopControlError):
        desktop.press_key("ctrl+alt+delete")


def test_rejects_typing_into_password_fields():
    backend = FakeBackend(password_field=True)
    with pytest.raises(DesktopControlError, match="password"):
        controller(backend).type_text("not-a-real-password")
    assert backend.actions == []


def test_fails_closed_when_password_field_cannot_be_checked():
    class UnknownPasswordState(FakeBackend):
        def is_password_field(self):
            return None

    backend = UnknownPasswordState()
    with pytest.raises(DesktopControlError, match="verify"):
        controller(backend).type_text("ordinary text")
    assert backend.actions == []


def test_types_text_only_after_confirming_focused_control_is_not_password():
    backend = FakeBackend(password_field=False)
    controller(backend).type_text("Hello MANISHA")
    assert backend.actions == [("type", "Hello MANISHA")]


def test_rejects_oversized_text_and_scroll_values():
    backend = FakeBackend()
    desktop = controller(backend)
    with pytest.raises(DesktopControlError):
        desktop.type_text("x" * 4001)
    with pytest.raises(DesktopControlError):
        desktop.scroll(10001)
    assert backend.actions == []



def test_task_stop_releases_held_inputs_and_blocks_followup_actions():
    from manisha.core.task_session import TaskSession

    backend = FakeBackend()
    session = TaskSession()
    desktop = DesktopController(
        backend, task_session=session, full_control_enabled=True
    )
    session.stop()
    assert backend.actions == [("release_all_inputs",)]
    from manisha.core.task_session import TaskCancelledError
    with pytest.raises(TaskCancelledError):
        desktop.click(10, 10)
    assert backend.actions == [("release_all_inputs",)]


def test_task_stop_callbacks_run_once_even_when_stop_is_repeated():
    from manisha.core.task_session import TaskSession

    session = TaskSession()
    calls = []
    session.add_stop_callback(lambda: calls.append("released"))
    session.stop()
    session.stop()
    assert calls == ["released"]


def test_callback_registered_after_stop_runs_immediately():
    from manisha.core.task_session import TaskSession

    session = TaskSession()
    session.stop()
    calls = []
    session.add_stop_callback(lambda: calls.append("released"))
    assert calls == ["released"]


def test_failing_stop_callback_does_not_prevent_other_cleanup():
    from manisha.core.task_session import TaskSession

    session = TaskSession()
    calls = []
    def fail():
        raise RuntimeError("device cleanup failed")
    session.add_stop_callback(fail)
    session.add_stop_callback(lambda: calls.append("second"))
    session.stop()
    assert calls == ["second"]
    assert session.is_active() is False


def test_windows_backend_cleanup_delegates_to_freefall_agent_input_tracking():
    calls = []

    class FakeAdapter:
        def release_all_inputs(self):
            calls.append("release_agent_held_inputs")

    from manisha.core.desktop_control import WindowsDesktopBackend
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._input_adapter = FakeAdapter()
    backend.release_all_inputs()
    assert calls == ["release_agent_held_inputs"]

def test_move_mouse_and_double_click_are_screen_bounded():
    backend = FakeBackend()
    desktop = controller(backend)
    desktop.move_mouse(100, 200)
    desktop.double_click(300, 400)
    assert backend.actions == [("move", 100, 200), ("double_click", 300, 400)]


def test_drag_requires_both_points_inside_screen_and_bounded_duration():
    backend = FakeBackend()
    desktop = controller(backend)
    desktop.drag(10, 20, 100, 200, duration=0.5)
    assert backend.actions == [("drag", 10, 20, 100, 200, 0.5)]
    with pytest.raises(DesktopControlError):
        desktop.drag(-1, 20, 100, 200, duration=0.5)
    with pytest.raises(DesktopControlError):
        desktop.drag(10, 20, 100, 200, duration=10)
    assert len(backend.actions) == 1


def test_window_listing_is_bounded_and_activation_requires_unique_title():
    backend = FakeBackend()
    backend.list_windows = lambda limit: [{"title": "Notepad", "visible": True, "enabled": True}]
    backend.activate_window = lambda title: backend.actions.append(("activate_window", title))
    desktop = controller(backend)
    assert desktop.list_windows() == [{"title": "Notepad", "visible": True, "enabled": True}]
    desktop.activate_window("Notepad")
    assert backend.actions == [("activate_window", "Notepad")]


def test_press_key_allows_common_window_and_browser_navigation_shortcuts():
    backend = FakeBackend()
    desktop = controller(backend)
    for key in ("alt+tab", "alt+f4", "win+e", "win+d", "ctrl+w", "ctrl+t", "ctrl+tab"):
        desktop.press_key(key)
    assert [item[1] for item in backend.actions] == [
        "alt+tab", "alt+f4", "win+e", "win+d", "ctrl+w", "ctrl+t", "ctrl+tab"
    ]


def test_set_control_value_requires_nonempty_bounded_text_and_backend_verification():
    backend = FakeBackend()
    backend.operate_control = lambda name, operation, value=None: backend.actions.append(
        ("operate", name, operation, value)
    )
    desktop = controller(backend)
    desktop.operate_control("Search", "set_value", "invoice 123")
    assert backend.actions == [("operate", "Search", "set_value", "invoice 123")]
    with pytest.raises(DesktopControlError):
        desktop.operate_control("Search", "set_value", "")
    assert len(backend.actions) == 1

def test_move_mouse_and_double_click_are_screen_bounded():
    backend = FakeBackend()
    desktop = controller(backend)
    desktop.move_mouse(100, 200)
    desktop.double_click(300, 400)
    assert backend.actions == [("move", 100, 200), ("double_click", 300, 400)]


def test_drag_requires_both_points_inside_screen_and_bounded_duration():
    backend = FakeBackend()
    desktop = controller(backend)
    desktop.drag(10, 20, 100, 200, duration=0.5)
    assert backend.actions == [("drag", 10, 20, 100, 200, 0.5)]
    with pytest.raises(DesktopControlError):
        desktop.drag(-1, 20, 100, 200, duration=0.5)
    with pytest.raises(DesktopControlError):
        desktop.drag(10, 20, 100, 200, duration=10)
    assert len(backend.actions) == 1


def test_window_listing_is_bounded_and_activation_requires_unique_title():
    backend = FakeBackend()
    backend.list_windows = lambda limit: [{"title": "Notepad", "visible": True, "enabled": True}]
    backend.activate_window = lambda title: backend.actions.append(("activate_window", title))
    desktop = controller(backend)
    assert desktop.list_windows() == [{"title": "Notepad", "visible": True, "enabled": True}]
    desktop.activate_window("Notepad")
    assert backend.actions == [("activate_window", "Notepad")]


def test_press_key_allows_common_window_and_browser_navigation_shortcuts():
    backend = FakeBackend()
    desktop = controller(backend)
    for key in ("alt+tab", "alt+f4", "win+e", "win+d", "ctrl+w", "ctrl+t", "ctrl+tab"):
        desktop.press_key(key)
    assert [item[1] for item in backend.actions] == [
        "alt+tab", "alt+f4", "win+e", "win+d", "ctrl+w", "ctrl+t", "ctrl+tab"
    ]


def test_set_control_value_requires_nonempty_bounded_text_and_backend_verification():
    backend = FakeBackend()
    backend.operate_control = lambda name, operation, value=None: backend.actions.append(
        ("operate", name, operation, value)
    )
    desktop = controller(backend)
    desktop.operate_control("Search", "set_value", "invoice 123")
    assert backend.actions == [("operate", "Search", "set_value", "invoice 123")]
    with pytest.raises(DesktopControlError):
        desktop.operate_control("Search", "set_value", "")
    assert len(backend.actions) == 1


def test_emergency_stop_interrupts_long_text_entry_between_bounded_chunks():
    from manisha.core.task_session import TaskCancelledError, TaskSession
    backend = FakeBackend()
    session = TaskSession()
    desktop = DesktopController(backend, task_session=session, full_control_enabled=True)
    original_type = backend.type_text
    def stop_after_first_chunk(value):
        original_type(value)
        session.stop("emergency_stop")
    backend.type_text = stop_after_first_chunk
    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        desktop.type_text("x" * 100)
    typed = [item[1] for item in backend.actions if item[0] == "type"]
    assert typed == ["x" * 32]
    assert ("release_all_inputs",) in backend.actions

def test_cancelled_task_does_not_type_any_text():
    from manisha.core.task_session import TaskCancelledError, TaskSession
    backend = FakeBackend()
    session = TaskSession()
    desktop = DesktopController(backend, task_session=session, full_control_enabled=True)
    session.stop("user_cancelled")
    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        desktop.type_text("ordinary text")
    assert not any(item[0] == "type" for item in backend.actions)


def test_windows_backend_drag_stops_promptly_when_task_is_cancelled():
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    class FakeUser32:
        def __init__(self):
            self.batches = []
        def GetSystemMetrics(self, index):
            return {76: 0, 77: 0, 78: 1200, 79: 800}[index]
        def SendInput(self, count, batch, size):
            self.batches.append([batch[i] for i in range(count)])
            return count

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._user32 = FakeUser32()
    session = TaskSession()
    backend.bind_task_session(session)
    original_wait = session.wait_for_stop
    waits = []
    def stop_during_wait(timeout=None):
        waits.append(timeout)
        if len(waits) == 2:
            session.stop("emergency_stop")
            return True
        return original_wait(timeout=0)
    session.wait_for_stop = stop_during_wait

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.drag(0, 0, 100, 100, 0.5)

    assert len(backend._user32.batches) < 26
    assert backend._user32.batches[-1][-1].mi.dwFlags == 0x0004

def test_windows_backend_scroll_checks_emergency_stop_between_bounded_batches():
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    class FakeUser32:
        def __init__(self):
            self.wheel_data = []
        def SendInput(self, count, batch, size):
            self.wheel_data.extend(
                batch[i].mi.mouseData for i in range(count)
                if batch[i].type == 0 and batch[i].mi.dwFlags == 0x0800
            )
            return count

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._user32 = FakeUser32()
    session = TaskSession()
    backend.bind_task_session(session)
    def stop_after_first_batch(timeout=None):
        session.stop("emergency_stop")
        return True
    session.wait_for_stop = stop_after_first_batch

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.scroll(35)

    assert backend._user32.wheel_data == [1200]

def test_windows_backend_window_enumeration_stops_when_task_is_cancelled():
    from types import SimpleNamespace
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()
    class FakeWindow:
        def __init__(self, title):
            self.title = title
            self.reads = 0
        def window_text(self):
            self.reads += 1
            if self.title == "First":
                session.stop("emergency_stop")
            return self.title
        def is_visible(self):
            return True
        def is_enabled(self):
            return True

    first, second = FakeWindow("First"), FakeWindow("Second")
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._desktop = lambda backend: SimpleNamespace(windows=lambda: [first, second])
    backend.bind_task_session(session)

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.list_windows()

    assert first.reads == 1
    assert second.reads == 0


def test_windows_backend_control_inspection_propagates_cancellation():
    from types import SimpleNamespace
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()
    class FakeControl:
        element_info = SimpleNamespace(name="First", control_type="Button")
        def is_visible(self):
            session.stop("user_cancelled")
            return True
    window = FakeControl()
    window.get_focus = lambda: None
    window.descendants = lambda: [FakeControl()]
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._desktop = lambda backend: SimpleNamespace(get_active=lambda: window)
    backend.bind_task_session(session)

    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        backend.inspect_controls()



@pytest.mark.parametrize("operation,control_type,value", [
    ("select_option", "ComboBox", "Monthly"),
    ("set_checkbox", "CheckBox", True),
    ("select_radio", "RadioButton", None),
    ("set_value", "Edit", "invoice 123"),
])
def test_windows_backend_control_operation_stops_before_post_action_verification(
    operation, control_type, value
):
    from types import SimpleNamespace
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()
    calls = []

    class FakeControl:
        element_info = SimpleNamespace(name="Target", control_type=control_type)
        def is_visible(self): return True
        def is_enabled(self): return True
        def is_password(self): return False
        def select(self, *args):
            calls.append("action")
            session.stop("emergency_stop")
        def toggle(self):
            calls.append("action")
            session.stop("emergency_stop")
        def get_toggle_state(self):
            calls.append("verify")
            return 0
        def selected_text(self):
            calls.append("verify")
            return value
        def is_selected(self):
            calls.append("verify")
            return True
        def set_edit_text(self, text):
            calls.append("action")
            session.stop("emergency_stop")
        def window_text(self):
            calls.append("verify")
            return value

    control = FakeControl()
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend.bind_task_session(session)
    backend._active_controls = lambda: ([], [control])

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.operate_control("Target", operation, value)
    expected_calls = ["verify", "action"] if operation == "set_checkbox" else ["action"]
    assert calls == expected_calls


def test_windows_backend_active_control_scan_checks_stop_after_last_control():
    from types import SimpleNamespace
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()
    class FakeControl:
        element_info = SimpleNamespace(name="Last", control_type="Button")
        def is_visible(self): return True
        def rectangle(self): return SimpleNamespace(left=0, top=0, right=10, bottom=10)
        def is_enabled(self):
            session.stop("user_cancelled")
            return True
    window = FakeControl()
    window.descendants = lambda: []
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._desktop = lambda backend: SimpleNamespace(get_active=lambda: window)
    backend.bind_task_session(session)

    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        backend.inspect_controls()


def test_windows_backend_control_click_propagates_stop_after_click():
    from types import SimpleNamespace
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()
    calls = []
    class FakeControl:
        element_info = SimpleNamespace(name="Save", control_type="Button")
        def is_visible(self): return True
        def is_enabled(self): return True
        def click_input(self):
            calls.append("clicked")
            session.stop("emergency_stop")
    control = FakeControl()
    window = SimpleNamespace(descendants=lambda: [control])
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._desktop = lambda backend: SimpleNamespace(get_active=lambda: window)
    backend._active_controls = lambda: ([{
        "name": "Save", "visible": True, "enabled": True,
        "control_type": "Button", "rect": [0, 0, 10, 10],
    }], [control])
    backend.bind_task_session(session)

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.click_control("Save")
    assert calls == ["clicked"]


@pytest.mark.parametrize("method,args", [
    ("click", (10, 20)),
    ("move_mouse", (10, 20)),
    ("double_click", (10, 20)),
    ("drag", (1, 2, 3, 4)),
    ("activate_window", ("Notepad",)),
    ("press_key", ("enter",)),
    ("scroll", (-2,)),
    ("type_text", ("ordinary text",)),
    ("click_control", ("Save",)),
    ("operate_control", ("Search", "set_value", "invoice 123")),
    ("open_url", ("https://example.com",)),
    ("list_windows", ()),
    ("inspect_controls", ()),
])
def test_controller_reports_cancellation_during_every_desktop_action(method, args):
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()
    backend = FakeBackend()
    backend.list_windows = lambda limit: [
        {"title": "Notepad", "visible": True, "enabled": True}
    ]
    backend.inspect_controls = lambda query=None, limit=40: []
    calls = []

    def stop_during_action(*action_args, **action_kwargs):
        calls.append((action_args, action_kwargs))
        session.stop("emergency_stop")
        return [] if method == "list_windows" else None

    setattr(backend, method, stop_during_action)
    desktop = DesktopController(
        backend, task_session=session, full_control_enabled=True
    )

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        getattr(desktop, method)(*args)

    assert len(calls) == 1


def test_windows_backend_window_listing_checks_stop_after_final_window():
    from types import SimpleNamespace
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()

    class FakeWindow:
        def window_text(self):
            return "Notepad"
        def is_visible(self):
            return True
        def is_enabled(self):
            session.stop("user_cancelled")
            return True

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._desktop = lambda backend: SimpleNamespace(windows=lambda: [FakeWindow()])
    backend.bind_task_session(session)

    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        backend.list_windows()


@pytest.mark.parametrize("method,args", [
    ("click", (10, 20)),
    ("press_key", ("enter",)),
    ("move_mouse", (10, 20)),
    ("double_click", (10, 20)),
    ("type_text", ("ordinary text",)),
    ("open_url", ("https://example.com",)),
])
def test_windows_backend_discrete_action_checks_stop_after_device_action(
    method, args, monkeypatch
):
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()
    calls = []

    class FakeUser32:
        def __init__(self):
            self.first_action = True
        def GetSystemMetrics(self, index):
            return {76: 0, 77: 0, 78: 1200, 79: 800}[index]
        def SendInput(self, count, batch, size):
            if self.first_action:
                calls.append(("SendInput", count))
                self.first_action = False
                session.stop("emergency_stop")
            return count

    class FakePyAutoGUI:
        def keyUp(self, _key): pass
        def mouseUp(self, _button): pass

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._user32 = FakeUser32()
    backend._pyautogui = FakePyAutoGUI()
    backend.bind_task_session(session)
    if method == "type_text":
        monkeypatch.setattr("manisha.core.desktop_control.time.sleep", lambda _seconds: None)
    if method == "open_url":
        def open_browser(*args, **kwargs):
            calls.append(("open_url", args[0]))
            session.stop("emergency_stop")
            return True
        monkeypatch.setattr("manisha.core.desktop_control.webbrowser.open", open_browser)

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        getattr(backend, method)(*args)
    assert calls == [("open_url", "https://example.com")] if method == "open_url" else len(calls) == 1

@pytest.mark.parametrize("method,args", [
    ("click", (10, 20)),
    ("press_key", ("enter",)),
    ("move_mouse", (10, 20)),
    ("double_click", (10, 20)),
    ("type_text", ("ordinary text",)),
    ("open_url", ("https://example.com",)),
])
def test_windows_backend_discrete_action_checks_stop_before_device_action(
    method, args, monkeypatch
):
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()
    session.stop("user_cancelled")
    calls = []

    class FakeUser32:
        def GetSystemMetrics(self, index):
            return {76: 0, 77: 0, 78: 1200, 79: 800}[index]
        def SendInput(self, count, batch, size):
            calls.append(("SendInput", count))
            return count

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._user32 = FakeUser32()
    backend._pyautogui = type("FakePyAutoGUI", (), {"keyUp": lambda *a: None, "mouseUp": lambda *a, **k: None})()
    backend.bind_task_session(session)
    if method == "type_text":
        monkeypatch.setattr("manisha.core.desktop_control.time.sleep", lambda _seconds: None)
    if method == "open_url":
        monkeypatch.setattr(
            "manisha.core.desktop_control.webbrowser.open",
            lambda *args, **kwargs: calls.append(("open_url", args, kwargs)) or True,
        )

    with pytest.raises(TaskCancelledError, match="user_cancelled"):
        getattr(backend, method)(*args)
    assert calls == []

def test_windows_backend_drag_releases_mouse_when_native_input_batch_is_partial():
    from manisha.core.desktop_control import WindowsDesktopBackend, DesktopControlError

    class FakeUser32:
        def __init__(self):
            self.calls = 0
            self.last_flags = None
        def GetSystemMetrics(self, index):
            return {76: 0, 77: 0, 78: 1200, 79: 800}[index]
        def SendInput(self, count, batch, size):
            self.calls += 1
            self.last_flags = [batch[i].mi.dwFlags for i in range(count) if batch[i].type == 0]
            return count - 1 if self.calls == 1 else count

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._user32 = FakeUser32()

    with pytest.raises(DesktopControlError, match="only part"):
        backend.drag(0, 0, 100, 100, 0.1)
    assert backend._user32.calls >= 2
    assert backend._user32.last_flags == [0x0004]

def test_windows_backend_drag_cleanup_does_not_mask_emergency_stop():
    from manisha.core.desktop_control import WindowsDesktopBackend
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()

    class FakeUser32:
        def __init__(self):
            self.calls = 0
            self.last_flags = []
        def GetSystemMetrics(self, index):
            return {76: 0, 77: 0, 78: 1200, 79: 800}[index]
        def SendInput(self, count, batch, size):
            self.calls += 1
            if self.calls == 1:
                session.stop("emergency_stop")
            self.last_flags = [batch[i].mi.dwFlags for i in range(count) if batch[i].type == 0]
            return count

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._user32 = FakeUser32()
    backend.bind_task_session(session)

    with pytest.raises(TaskCancelledError, match="emergency_stop"):
        backend.drag(0, 0, 100, 100, 0.1)
    assert backend._user32.calls >= 2
    assert backend._user32.last_flags == [0x0004]

@pytest.mark.parametrize("url", [
    "http://localhost./admin",
    "http://service.localhost./admin",
    "http://printer.local./status",
    "http://127.0.0.1./admin",
    "http://192.168.1.10./",
    "http://[::1]/",
])
def test_browser_navigation_rejects_local_destinations_with_trailing_dot(url):
    backend = FakeBackend()
    backend.open_url = lambda value: backend.actions.append(("open_url", value))
    desktop = controller(backend)
    with pytest.raises(DesktopControlError, match="public HTTP"):
        desktop.open_url(url)
    assert backend.actions == []


def test_browser_navigation_rejects_embedded_credentials_and_non_http_schemes():
    backend = FakeBackend()
    backend.open_url = lambda value: backend.actions.append(("open_url", value))
    desktop = controller(backend)
    for url in ("https://user:pass@example.com/", "file:///C:/Windows/win.ini",
                "ftp://example.com/file"):
        with pytest.raises(DesktopControlError, match="public HTTP"):
            desktop.open_url(url)
    assert backend.actions == []


def test_browser_navigation_accepts_public_http_url_and_calls_backend():
    backend = FakeBackend()
    backend.open_url = lambda value: backend.actions.append(("open_url", value))
    desktop = controller(backend)
    desktop.open_url("https://example.com/help")
    assert backend.actions == [("open_url", "https://example.com/help")]


def test_browser_navigation_normalizes_unicode_dns_dot_before_local_host_check():
    backend = FakeBackend()
    backend.open_url = lambda value: backend.actions.append(("open_url", value))
    desktop = controller(backend)
    with pytest.raises(DesktopControlError, match="public HTTP"):
        desktop.open_url("http://localhost。/admin")
    assert backend.actions == []


@pytest.mark.parametrize("url", [
    "http://2130706433/admin",
    "http://0x7f000001/admin",
    "http://0177.0.0.1/admin",
])
def test_browser_navigation_rejects_noncanonical_numeric_loopback_hosts(url):
    backend = FakeBackend()
    backend.open_url = lambda value: backend.actions.append(("open_url", value))
    desktop = controller(backend)
    with pytest.raises(DesktopControlError, match="public HTTP"):
        desktop.open_url(url)
    assert backend.actions == []


def test_normalize_absolute_maps_virtual_desktop_edges():
    from manisha.core.desktop_control import normalize_absolute

    assert normalize_absolute(-1920, 0, -1920, 0, 3840, 1080) == (0, 0)
    assert normalize_absolute(1919, 1079, -1920, 0, 3840, 1080) == (65535, 65535)


def test_normalize_absolute_rejects_invalid_virtual_desktop_size():
    from manisha.core.desktop_control import normalize_absolute

    with pytest.raises(ValueError, match="dimensions"):
        normalize_absolute(0, 0, 0, 0, 1, 1080)


def test_native_key_shortcut_sends_modifier_down_then_key_then_releases():
    from manisha.core.desktop_control import WindowsDesktopBackend

    class FakeUser32:
        def __init__(self):
            self.events = []

        def SendInput(self, count, batch, size):
            self.events.extend(batch[index] for index in range(count))
            return count

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._user32 = FakeUser32()
    backend._task_session = ActiveSession()
    backend.press_key("ctrl+s")

    assert [event.ki.wVk for event in backend._user32.events] == [0x11, 0x53, 0x53, 0x11]
    assert [event.ki.dwFlags for event in backend._user32.events] == [0, 0, 2, 2]


def test_native_unicode_typing_emits_utf16_units_and_releases_each_unit(monkeypatch):
    from manisha.core import desktop_control
    from manisha.core.desktop_control import WindowsDesktopBackend

    class FakeUser32:
        def __init__(self):
            self.events = []

        def SendInput(self, count, batch, size):
            self.events.extend(batch[index] for index in range(count))
            return count

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._user32 = FakeUser32()
    backend._task_session = ActiveSession()
    monkeypatch.setattr(desktop_control.time, "sleep", lambda _seconds: None)
    backend.type_text("A🙂")

    assert [event.ki.wScan for event in backend._user32.events] == [
        0x0041, 0x0041, 0xD83D, 0xD83D, 0xDE42, 0xDE42
    ]
    assert [event.ki.dwFlags for event in backend._user32.events] == [
        4, 6, 4, 6, 4, 6
    ]


def test_native_input_cleanup_still_runs_after_task_stop():
    from manisha.core.desktop_control import WindowsDesktopBackend

    class FakeUser32:
        def __init__(self):
            self.count = 0

        def SendInput(self, count, batch, size):
            self.count += count
            return count

    class FakePyAutoGUI:
        def keyUp(self, _key):
            pass

        def mouseUp(self, button):
            pass

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._user32 = FakeUser32()
    backend._task_session = StoppedSession()
    backend._pyautogui = FakePyAutoGUI()
    backend.release_all_inputs()

    assert backend._user32.count > 0



def test_desktop_controller_accepts_coordinates_on_all_virtual_monitors():
    class MultiMonitorBackend(FakeBackend):
        def screen_bounds(self):
            return (-1920, 0, 3840, 1080)

    backend = MultiMonitorBackend()
    desktop = controller(backend)
    desktop.click(-1919, 0)
    desktop.move_mouse(1919, 1079)
    assert backend.actions == [
        ("click", -1919, 0),
        ("move", 1919, 1079),
    ]


@pytest.mark.parametrize("x,y", [(-1921, 0), (0, -1), (1920, 0), (0, 1080)])
def test_desktop_controller_rejects_points_outside_virtual_monitor_union(x, y):
    class MultiMonitorBackend(FakeBackend):
        def screen_bounds(self):
            return (-1920, 0, 3840, 1080)

    backend = MultiMonitorBackend()
    with pytest.raises(DesktopControlError):
        controller(backend).click(x, y)
    assert backend.actions == []



def test_close_window_requires_one_exact_visible_enabled_window():
    backend = FakeBackend()
    backend.list_windows = lambda limit: [
        {"title": "Book1 - Excel", "visible": True, "enabled": True}
    ]
    backend.close_window = lambda title: backend.actions.append(("close_window", title))
    desktop = controller(backend)
    desktop.close_window("Book1 - Excel")
    assert backend.actions == [("close_window", "Book1 - Excel")]


@pytest.mark.parametrize("windows", [
    [],
    [{"title": "Book1 - Excel", "visible": False, "enabled": True}],
    [{"title": "Book1 - Excel", "visible": True, "enabled": False}],
    [
        {"title": "Book1 - Excel", "visible": True, "enabled": True},
        {"title": "Book1 - Excel", "visible": True, "enabled": True},
    ],
])
def test_close_window_rejects_missing_hidden_disabled_or_ambiguous_targets(windows):
    backend = FakeBackend()
    backend.list_windows = lambda limit: windows
    backend.close_window = lambda title: backend.actions.append(("close_window", title))
    with pytest.raises(DesktopControlError):
        controller(backend).close_window("Book1 - Excel")
    assert backend.actions == []


def test_close_window_rejects_non_exact_title():
    backend = FakeBackend()
    backend.list_windows = lambda limit: [
        {"title": "Book1 - Excel", "visible": True, "enabled": True}
    ]
    backend.close_window = lambda title: backend.actions.append(("close_window", title))
    with pytest.raises(DesktopControlError):
        controller(backend).close_window("Excel")
    assert backend.actions == []



def test_desktop_controller_chunks_text_on_grapheme_boundaries():
    from manisha.core.freefall_compat import type_chunks

    value = "👩‍💻" + "कि" * 20 + "a" * 33
    backend = FakeBackend()
    controller(backend).type_text(value)
    assert backend.actions == [("type", chunk) for chunk in type_chunks(value, limit=32)]
