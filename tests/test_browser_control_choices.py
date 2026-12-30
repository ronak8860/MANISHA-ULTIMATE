import pytest

from manisha.core.desktop_control import DesktopControlError, DesktopController
from manisha.core.desktop_tools import register_desktop_tools
from manisha.core.task_session import TaskSession
from manisha.core.tool_registry import ToolRegistry


class FakeBackend:
    def __init__(self):
        self.actions = []
        self.controls = [
            {"name": "Language", "control_type": "ComboBox", "visible": True, "enabled": True},
            {"name": "Enable listening", "control_type": "CheckBox", "visible": True, "enabled": True},
            {"name": "Remember me", "control_type": "RadioButton", "visible": True, "enabled": True},
        ]

    def inspect_controls(self, query=None, limit=40):
        items = self.controls
        if query:
            items = [item for item in items if query.casefold() in item["name"].casefold()]
        return items[:limit]

    def click_control(self, name):
        self.actions.append(("click", name))

    def operate_control(self, name, operation, value=None):
        self.actions.append((operation, name, value))


def make_registry(request):
    backend = FakeBackend()
    session = TaskSession()
    controller = DesktopController(backend, task_session=session, full_control_enabled=True)
    registry = ToolRegistry()
    register_desktop_tools(registry, controller, user_request=request)
    return registry, backend, session


def call(registry, name, payload, session):
    return registry.call(name, payload, full_control_enabled=True, task_active=session.is_active())


def test_registers_combo_checkbox_and_radio_tools():
    registry, _, session = make_registry(
        "Select English in the Language dropdown, check Enable listening, and select Remember me."
    )
    names = {item["name"] for item in registry.describe()}
    assert {
        "desktop.select_browser_option",
        "desktop.set_browser_checkbox",
        "desktop.select_browser_radio",
    } <= names


def test_select_dropdown_can_discover_control_but_requires_exact_user_supplied_option():
    request = "Select English in the Language dropdown."
    registry, backend, session = make_registry(request)
    result = call(registry, "desktop.select_browser_option",
                  {"control_name": "Language", "option": "English"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("select_option", "Language", "English")]


def test_dropdown_rejects_model_invented_option():
    registry, backend, session = make_registry("Select English in the Language dropdown.")
    with pytest.raises(DesktopControlError, match="exact option"):
        call(registry, "desktop.select_browser_option",
             {"control_name": "Language", "option": "Hindi"}, session)
    assert backend.actions == []


def test_checkbox_can_be_checked_only_when_user_says_check():
    registry, backend, session = make_registry("Check Enable listening.")
    result = call(registry, "desktop.set_browser_checkbox",
                  {"control_name": "Enable listening", "checked": True}, session)
    assert result["status"] == "success"
    assert backend.actions == [("set_checkbox", "Enable listening", True)]


def test_checkbox_rejects_unrequested_state_change():
    registry, backend, session = make_registry("Check Enable listening.")
    with pytest.raises(DesktopControlError, match="check or uncheck"):
        call(registry, "desktop.set_browser_checkbox",
             {"control_name": "Enable listening", "checked": False}, session)
    assert backend.actions == []


def test_radio_selection_requires_exact_named_option():
    registry, backend, session = make_registry("Select Remember me.")
    result = call(registry, "desktop.select_browser_radio",
                  {"control_name": "Remember me"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("select_radio", "Remember me", None)]


def test_non_payment_task_can_use_visible_choice_controls_without_repeat_approval():
    registry, backend, session = make_registry(
        "Delete the old draft and choose English."
    )
    result = call(registry, "desktop.select_browser_option",
                  {"control_name": "Language", "option": "English"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("select_option", "Language", "English")]


def test_payment_task_still_blocks_choice_controls():
    registry, backend, session = make_registry("Complete the payment and select English.")
    with pytest.raises(DesktopControlError, match="payment or credential"):
        call(registry, "desktop.select_browser_option",
             {"control_name": "Language", "option": "English"}, session)
    assert backend.actions == []


def test_controller_refuses_unknown_operation():
    backend = FakeBackend()
    session = TaskSession()
    controller = DesktopController(backend, task_session=session, full_control_enabled=True)
    with pytest.raises(DesktopControlError, match="not supported"):
        controller.operate_control("Language", "submit")
    assert backend.actions == []


class FakeUIAControl:
    def __init__(self, name, control_type, state=0):
        self.element_info = type("Info", (), {"name": name, "control_type": control_type})()
        self.state = state
        self.visible = True
        self.enabled = True
        self.selected = None
        self.toggled = 0

    def is_visible(self):
        return self.visible

    def is_enabled(self):
        return self.enabled

    def select(self, value=None):
        if self.element_info.control_type == "RadioButton":
            self.state = 1
        else:
            self.selected = value

    def selected_text(self):
        return [self.selected] if self.selected is not None else []

    def get_toggle_state(self):
        return self.state

    def toggle(self):
        self.state = 1 - self.state
        self.toggled += 1

    def is_selected(self):
        return self.state == 1


def make_windows_backend(control):
    from manisha.core.desktop_control import WindowsDesktopBackend
    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._active_controls = lambda: ([], [control])
    return backend


def test_windows_backend_selects_and_verifies_combo_option():
    control = FakeUIAControl("Language", "ComboBox")
    backend = make_windows_backend(control)
    backend.operate_control("Language", "select_option", "English")
    assert control.selected == "English"


def test_windows_backend_changes_checkbox_only_when_needed_and_verifies():
    control = FakeUIAControl("Enable listening", "CheckBox", state=0)
    backend = make_windows_backend(control)
    backend.operate_control("Enable listening", "set_checkbox", True)
    assert control.state == 1
    assert control.toggled == 1
    backend.operate_control("Enable listening", "set_checkbox", True)
    assert control.toggled == 1


def test_windows_backend_selects_and_verifies_radio_option():
    control = FakeUIAControl("Remember me", "RadioButton", state=0)
    backend = make_windows_backend(control)
    backend.operate_control("Remember me", "select_radio")
    assert control.state == 1
    assert control.is_selected() is True


def test_windows_backend_refuses_control_type_mismatch():
    control = FakeUIAControl("Language", "Edit")
    backend = make_windows_backend(control)
    with pytest.raises(DesktopControlError, match="does not match"):
        backend.operate_control("Language", "select_option", "English")


class FakeEditableUIAControl:
    def __init__(self, password=False):
        self.element_info = type("Info", (), {"name": "Email address", "control_type": "Edit"})()
        self.password = password
        self.value = ""

    def is_visible(self):
        return True

    def is_enabled(self):
        return True

    def is_password(self):
        return self.password

    def set_edit_text(self, value):
        self.value = value

    def window_text(self):
        return self.value


def test_windows_backend_sets_and_verifies_non_password_edit_field():
    control = FakeEditableUIAControl(password=False)
    backend = make_windows_backend(control)
    backend.operate_control("Email address", "set_value", "ronak@example.com")
    assert control.value == "ronak@example.com"


@pytest.mark.parametrize("password_state", [True, None])
def test_windows_backend_refuses_password_or_unknown_edit_field(password_state):
    control = FakeEditableUIAControl(password=password_state)
    backend = make_windows_backend(control)
    with pytest.raises(DesktopControlError, match="cannot verify"):
        backend.operate_control("Email address", "set_value", "blocked")
    assert control.value == ""
