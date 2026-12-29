import pytest

from manisha.core.desktop_control import DesktopControlError
from manisha.core.tool_registry import ToolRegistry
from manisha.core.task_session import TaskSession
from manisha.core.desktop_tools import register_desktop_tools


class FakeBackend:
    def __init__(self, password=False):
        self.password = password
        self.actions = []

    def screen_size(self):
        return 1200, 800

    def click(self, x, y):
        self.actions.append(("click", x, y))

    def press_key(self, key):
        self.actions.append(("key", key))

    def scroll(self, amount):
        self.actions.append(("scroll", amount))

    def is_password_field(self):
        return self.password

    def type_text(self, value):
        self.actions.append(("type", value))

    def inspect_controls(self, query=None, limit=40):
        controls = [{"name": "Save", "control_type": "Button", "rect": [10, 20, 90, 50], "visible": True, "enabled": True}]
        if query:
            controls = [item for item in controls if query.casefold() in item["name"].casefold()]
        return controls[:limit]

    def click_control(self, name):
        if name.casefold() != "save":
            raise DesktopControlError("Control name is missing or ambiguous.")
        self.actions.append(("click_element", name))

    def open_url(self, url):
        self.actions.append(("open_url", url))


def make_registry(request, backend=None):
    from manisha.core.desktop_control import DesktopController

    session = TaskSession()
    backend = backend or FakeBackend()
    controller = DesktopController(
        backend, task_session=session, full_control_enabled=True
    )
    registry = ToolRegistry()
    register_desktop_tools(registry, controller, user_request=request)
    return registry, backend, session


def call(registry, name, payload, session):
    return registry.call(
        name, payload, full_control_enabled=True, task_active=session.is_active()
    )


def test_registers_four_desktop_tools_with_closed_schemas():
    registry, _, session = make_registry("Scroll down and press Enter.")
    names = {item["name"] for item in registry.describe()}
    assert names == {
        "desktop.click", "desktop.press_key", "desktop.scroll", "desktop.type_text",
        "desktop.inspect_screen", "desktop.click_element", "desktop.open_url"
    }


def test_click_requires_coordinates_explicitly_present_in_user_request():
    registry, backend, session = make_registry("Click at coordinates 120, 240.")
    result = call(registry, "desktop.click", {"x": 120, "y": 240}, session)
    assert result["status"] == "success"
    assert backend.actions == [("click", 120, 240)]


def test_click_rejects_coordinates_guessed_by_model():
    registry, backend, session = make_registry("Click the blue button.")
    with pytest.raises(DesktopControlError, match="explicitly supplied"):
        call(registry, "desktop.click", {"x": 120, "y": 240}, session)
    assert backend.actions == []


def test_press_key_uses_controller_allowlist():
    registry, backend, session = make_registry("Press Ctrl+C.")
    result = call(registry, "desktop.press_key", {"key": "ctrl+c"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("key", "ctrl+c")]


def test_scroll_executes_only_with_active_task_session():
    registry, backend, session = make_registry("Scroll down.")
    result = call(registry, "desktop.scroll", {"amount": -3}, session)
    assert result["status"] == "success"
    assert backend.actions == [("scroll", -3)]


def test_type_text_must_match_text_supplied_by_user():
    registry, backend, session = make_registry('Type "Hello MANISHA" into Notepad.')
    result = call(registry, "desktop.type_text", {"text": "Hello MANISHA"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("type", "Hello MANISHA")]


def test_type_text_rejects_model_invented_content():
    registry, backend, session = make_registry("Type the text I provided.")
    with pytest.raises(DesktopControlError, match="provided by the user"):
        call(registry, "desktop.type_text", {"text": "invented content"}, session)
    assert backend.actions == []


def test_type_text_still_refuses_password_fields():
    backend = FakeBackend(password=True)
    registry, backend, session = make_registry('Type "not a secret" into the field.', backend)
    with pytest.raises(DesktopControlError, match="password"):
        call(registry, "desktop.type_text", {"text": "not a secret"}, session)
    assert backend.actions == []


@pytest.mark.parametrize("tool,payload", [
    ("desktop.press_key", {"key": "enter"}),
    ("desktop.scroll", {"amount": -2}),
])
def test_sensitive_payment_tasks_block_all_desktop_actions(tool, payload):
    registry, backend, session = make_registry("Please complete the payment.")
    with pytest.raises(DesktopControlError, match="sensitive or irreversible"):
        call(registry, tool, payload, session)
    assert backend.actions == []


@pytest.mark.parametrize("user_prompt", [
    "Delete the selected file.",
    "Send this message.",
    "Install the requested software.",
])
def test_irreversible_or_external_tasks_block_desktop_actions(user_prompt):
    registry, backend, session = make_registry(user_prompt)
    with pytest.raises(DesktopControlError, match="sensitive or irreversible"):
        call(registry, "desktop.press_key", {"key": "enter"}, session)
    assert backend.actions == []


def test_click_rejects_numbers_not_written_as_a_coordinate_pair():
    registry, backend, session = make_registry("My order is 120 and date is 240. Click the button.")
    with pytest.raises(DesktopControlError, match="explicitly supplied"):
        call(registry, "desktop.click", {"x": 120, "y": 240}, session)
    assert backend.actions == []


def test_type_text_requires_exact_case_sensitive_user_text():
    registry, backend, session = make_registry('Type "Hello MANISHA" into Notepad.')
    with pytest.raises(DesktopControlError, match="exactly match"):
        call(registry, "desktop.type_text", {"text": "hello manisha"}, session)
    assert backend.actions == []


def test_press_key_rejects_shortcut_not_requested_by_user():
    registry, backend, session = make_registry("Please explain this screen.")
    with pytest.raises(DesktopControlError, match="explicitly named"):
        call(registry, "desktop.press_key", {"key": "enter"}, session)
    assert backend.actions == []


def test_scroll_rejects_direction_not_requested_by_user():
    registry, backend, session = make_registry("Scroll down.")
    with pytest.raises(DesktopControlError, match="direction must be explicitly"):
        call(registry, "desktop.scroll", {"amount": 3}, session)
    assert backend.actions == []


def test_press_key_requires_an_explicit_action_verb():
    registry, backend, session = make_registry("Ctrl+C is a useful shortcut.")
    with pytest.raises(DesktopControlError, match="explicitly named"):
        call(registry, "desktop.press_key", {"key": "ctrl+c"}, session)
    assert backend.actions == []

def test_screen_inspection_returns_accessible_controls():
    registry, backend, session = make_registry("Look at the screen.")
    result = call(registry, "desktop.inspect_screen", {}, session)
    assert result["status"] == "success"
    assert result["result"]["controls"][0]["name"] == "Save"
    assert backend.actions == []


def test_element_click_requires_exact_target_in_user_request():
    registry, backend, session = make_registry('Click the "Save" button.')
    result = call(registry, "desktop.click_element", {"target": "Save"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("click_element", "Save")]


def test_element_click_rejects_target_not_named_by_user():
    registry, backend, session = make_registry("Click the blue button.")
    with pytest.raises(DesktopControlError, match="explicitly included"):
        call(registry, "desktop.click_element", {"target": "Save"}, session)
    assert backend.actions == []


def test_sensitive_task_blocks_screen_inspection_and_element_click():
    registry, backend, session = make_registry("Please complete the payment.")
    for name, payload in [
        ("desktop.inspect_screen", {}),
        ("desktop.click_element", {"target": "payment"}),
    ]:
        with pytest.raises(DesktopControlError, match="sensitive or irreversible"):
            call(registry, name, payload, session)
    assert backend.actions == []

def test_browser_navigation_opens_exact_user_supplied_https_url():
    registry, backend, session = make_registry("Open https://example.com/help in browser.")
    result = call(registry, "desktop.open_url", {"url": "https://example.com/help"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("open_url", "https://example.com/help")]


@pytest.mark.parametrize("url", [
    "https://evil.example",
    "javascript:alert(1)",
    "file:///C:/Windows/win.ini",
    "http://localhost/admin",
    "http://127.0.0.1/",
    "https://user:pass@example.com/",
])
def test_browser_navigation_rejects_unrequested_or_unsafe_urls(url):
    registry, backend, session = make_registry("Open https://example.com/help.")
    with pytest.raises(DesktopControlError):
        call(registry, "desktop.open_url", {"url": url}, session)
    assert backend.actions == []


def test_browser_navigation_is_blocked_for_sensitive_tasks():
    registry, backend, session = make_registry("Open the bank payment portal and complete payment.")
    with pytest.raises(DesktopControlError, match="sensitive or irreversible"):
        call(registry, "desktop.open_url", {"url": "https://example.com"}, session)
    assert backend.actions == []

@pytest.mark.parametrize("url", [
    "javascript:alert(1)",
    "file:///C:/Windows/win.ini",
    "http://localhost/",
    "http://127.0.0.1/",
    "https://user:pass@example.com/",
])
def test_controller_rejects_unsafe_explicit_navigation_targets(url):
    registry, backend, session = make_registry(f"Open {url}.")
    with pytest.raises(DesktopControlError, match="public HTTP"):
        call(registry, "desktop.open_url", {"url": url}, session)
    assert backend.actions == []
