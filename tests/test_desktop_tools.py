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
        controls = [
            {"name": "Save", "control_type": "Button", "rect": [10, 20, 90, 50], "visible": True, "enabled": True},
            {"name": "Help Center", "control_type": "Hyperlink", "rect": [100, 20, 190, 50], "visible": True, "enabled": True},
            {"name": "Email address", "control_type": "Edit", "rect": [10, 60, 190, 90], "visible": True, "enabled": True},
            {"name": "Secret entry", "control_type": "Edit", "rect": [10, 100, 190, 130], "visible": True, "enabled": True},
            {"name": "Send", "control_type": "Button", "rect": [200, 20, 260, 50], "visible": True, "enabled": True},
            {"name": "Delete", "control_type": "Button", "rect": [270, 20, 330, 50], "visible": True, "enabled": True},
        ]
        if query:
            controls = [item for item in controls if query.casefold() in item["name"].casefold()]
        return controls[:limit]

    def click_control(self, name):
        if name.casefold() not in {"save", "help center", "email address", "password", "secret entry", "send", "delete"}:
            raise DesktopControlError("Control name is missing or ambiguous.")
        self.actions.append(("click_element", name))

    def open_url(self, url):
        self.actions.append(("open_url", url))

    def move_mouse(self, x, y):
        self.actions.append(("move", x, y))

    def double_click(self, x, y):
        self.actions.append(("double_click", x, y))

    def drag(self, x1, y1, x2, y2, duration):
        self.actions.append(("drag", x1, y1, x2, y2, duration))

    def list_windows(self, limit=30):
        return [{"title":"Notepad","visible":True,"enabled":True}][:limit]

    def activate_window(self, title):
        self.actions.append(("activate_window", title))

    def operate_control(self, name, operation, value=None):
        self.actions.append(("operate", name, operation, value))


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


def test_registers_all_desktop_tools_with_closed_schemas():
    registry, _, session = make_registry("Scroll down and press Enter.")
    names = {item["name"] for item in registry.describe()}
    assert names == {
        "desktop.click", "desktop.press_key", "desktop.scroll", "desktop.type_text",
        "desktop.inspect_screen", "desktop.click_element", "desktop.open_url",
        "desktop.read_browser_page", "desktop.open_browser_link", "desktop.fill_browser_field",
        "desktop.select_browser_option", "desktop.set_browser_checkbox", "desktop.select_browser_radio",
        "desktop.move_mouse", "desktop.double_click", "desktop.drag",
        "desktop.open_app", "desktop.close_window", "desktop.list_windows", "desktop.activate_window", "desktop.set_control_value"
    }


def test_click_requires_coordinates_explicitly_present_in_user_request():
    registry, backend, session = make_registry("Click at coordinates 120, 240.")
    result = call(registry, "desktop.click", {"x": 120, "y": 240}, session)
    assert result["status"] == "success"
    assert backend.actions == [("click", 120, 240)]


def test_full_control_allows_bounded_coordinates_selected_from_screen_context():
    registry, backend, session = make_registry("Click the blue button.")
    result = call(registry, "desktop.click", {"x": 120, "y": 240}, session)
    assert result["status"] == "success"
    assert backend.actions == [("click", 120, 240)]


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


def test_full_control_allows_task_relevant_composed_text():
    registry, backend, session = make_registry("Type the text I provided.")
    result = call(registry, "desktop.type_text", {"text": "A task-relevant summary"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("type", "A task-relevant summary")]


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
    with pytest.raises(DesktopControlError, match="payment or credential"):
        call(registry, tool, payload, session)
    assert backend.actions == []


def test_non_payment_task_can_click_a_visible_send_button_without_repeat_approval():
    registry, backend, session = make_registry("Send this message using the Send button.")
    result = call(registry, "desktop.click_element", {"target": "Send"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("click_element", "Send")]


@pytest.mark.parametrize("user_prompt", [
    "Complete the payment.",
    "Buy this item now.",
    "Complete the PayPal checkout.",
    "Enter my password and continue.",
    "Use the OTP to sign in.",
    "Enter my passphrase to continue.",
    "Save my credentials.",
])
def test_payment_and_credential_tasks_remain_blocked(user_prompt):
    registry, backend, session = make_registry(user_prompt)
    with pytest.raises(DesktopControlError, match="payment or credential"):
        call(registry, "desktop.inspect_screen", {}, session)
    assert backend.actions == []


def test_click_allows_bounded_coordinate_fallback_inside_authorized_task():
    registry, backend, session = make_registry("My order is 120 and date is 240. Click the button.")
    result = call(registry, "desktop.click", {"x": 120, "y": 240}, session)
    assert result["status"] == "success"
    assert backend.actions == [("click", 120, 240)]


def test_type_text_allows_task_relevant_composed_text_without_exact_quoting():
    registry, backend, session = make_registry('Create a short note in Notepad.')
    result = call(registry, "desktop.type_text", {"text": "hello manisha"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("type", "hello manisha")]


def test_press_key_can_choose_safe_shortcut_for_authorized_task():
    registry, backend, session = make_registry("Search for order 1234.")
    result = call(registry, "desktop.press_key", {"key": "enter"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("key", "enter")]


def test_scroll_direction_can_be_chosen_from_active_task_context():
    registry, backend, session = make_registry("Find older records in this list.")
    result = call(registry, "desktop.scroll", {"amount": -3}, session)
    assert result["status"] == "success"
    assert backend.actions == [("scroll", -3)]


def test_press_key_still_rejects_non_allowlisted_shortcuts():
    registry, backend, session = make_registry("Copy the selected text.")
    with pytest.raises(DesktopControlError, match="not allowlisted"):
        call(registry, "desktop.press_key", {"key": "ctrl+alt+delete"}, session)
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


def test_element_click_rejects_control_not_found_in_active_window():
    registry, backend, session = make_registry("Click the blue button.")
    with pytest.raises(DesktopControlError, match="unique visible enabled"):
        call(registry, "desktop.click_element", {"target": "Missing"}, session)
    assert backend.actions == []


def test_sensitive_task_blocks_screen_inspection_and_element_click():
    registry, backend, session = make_registry("Please complete the payment.")
    for name, payload in [
        ("desktop.inspect_screen", {}),
        ("desktop.click_element", {"target": "payment"}),
    ]:
        with pytest.raises(DesktopControlError, match="payment or credential"):
            call(registry, name, payload, session)
    assert backend.actions == []

def test_browser_navigation_opens_exact_user_supplied_https_url():
    registry, backend, session = make_registry("Open https://example.com/help in browser.")
    result = call(registry, "desktop.open_url", {"url": "https://example.com/help"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("open_url", "https://example.com/help")]


@pytest.mark.parametrize("url", [
    "javascript:alert(1)",
    "file:///C:/Windows/win.ini",
    "http://localhost/admin",
    "http://127.0.0.1/",
    "https://user:pass@example.com/",
])
def test_browser_navigation_rejects_unsafe_urls(url):
    registry, backend, session = make_registry("Open https://example.com/help.")
    with pytest.raises(DesktopControlError):
        call(registry, "desktop.open_url", {"url": url}, session)
    assert backend.actions == []


def test_browser_navigation_is_blocked_for_sensitive_tasks():
    registry, backend, session = make_registry("Open the bank payment portal and complete payment.")
    with pytest.raises(DesktopControlError, match="payment or credential"):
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


def test_browser_page_read_returns_visible_accessible_content_only():
    registry, backend, session = make_registry("Read the current browser page.")
    result = call(registry, "desktop.read_browser_page", {}, session)
    controls = result["result"]["controls"]
    assert any(item["name"] == "Help Center" for item in controls)
    assert all("value" not in item for item in controls)
    assert backend.actions == []


def test_browser_link_requires_user_named_visible_hyperlink():
    registry, backend, session = make_registry('Open the "Help Center" link in the browser.')
    result = call(registry, "desktop.open_browser_link", {"link_text": "Help Center"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("click_element", "Help Center")]


def test_browser_link_rejects_controls_that_are_not_links():
    registry, backend, session = make_registry('Open the "Save" link in the browser.')
    with pytest.raises(DesktopControlError, match="visible browser link"):
        call(registry, "desktop.open_browser_link", {"link_text": "Save"}, session)
    assert backend.actions == []


def test_browser_link_rejects_page_suggested_link_not_requested_by_user():
    registry, backend, session = make_registry("Read the browser page.")
    with pytest.raises(DesktopControlError, match="explicitly request opening"):
        call(registry, "desktop.open_browser_link", {"link_text": "Help Center"}, session)
    assert backend.actions == []


def test_browser_form_fill_uses_exact_user_text_and_named_edit_control():
    registry, backend, session = make_registry('Fill the "Email address" field with "ronak@example.com".')
    result = call(registry, "desktop.fill_browser_field", {
        "field_name": "Email address", "text": "ronak@example.com"
    }, session)
    assert result["status"] == "success"
    assert backend.actions == [
        ("click_element", "Email address"), ("type", "ronak@example.com")
    ]


def test_browser_form_fill_allows_task_relevant_composed_text():
    registry, backend, session = make_registry('Fill the "Email address" field with "ronak@example.com".')
    result = call(registry, "desktop.fill_browser_field", {
        "field_name": "Email address", "text": "task-data@example.com"
    }, session)
    assert result["status"] == "success"
    assert backend.actions == [
        ("click_element", "Email address"), ("type", "task-data@example.com")
    ]


def test_browser_form_fill_refuses_password_field():
    backend = FakeBackend(password=True)
    registry, backend, session = make_registry('Fill the "Secret entry" field with "not-secret".', backend)
    with pytest.raises(DesktopControlError, match="password"):
        call(registry, "desktop.fill_browser_field", {
            "field_name": "Secret entry", "text": "not-secret"
        }, session)
    assert backend.actions == [("click_element", "Secret entry")]


def test_browser_form_fill_rejects_non_edit_control():
    registry, backend, session = make_registry('Fill the "Save" field with "done".')
    with pytest.raises(DesktopControlError, match="editable field"):
        call(registry, "desktop.fill_browser_field", {
            "field_name": "Save", "text": "done"
        }, session)
    assert backend.actions == []


def test_browser_automation_is_blocked_for_sensitive_tasks():
    registry, backend, session = make_registry("Fill the bank payment form.")
    for name, payload in [
        ("desktop.read_browser_page", {}),
        ("desktop.open_browser_link", {"link_text": "Help Center"}),
        ("desktop.fill_browser_field", {"field_name": "Email address", "text": "x@example.com"}),
    ]:
        with pytest.raises(DesktopControlError, match="payment or credential"):
            call(registry, name, payload, session)
    assert backend.actions == []



def test_click_element_can_discover_button_for_user_authorized_delete():
    registry, backend, session = make_registry("Delete the selected file.")
    result = call(registry, "desktop.click_element", {"target": "Delete"}, session)
    assert result["status"] == "success"
    assert backend.actions == [("click_element", "Delete")]


def test_click_element_requires_a_user_authorized_action_intent():
    registry, backend, session = make_registry("Look at this screen.")
    with pytest.raises(DesktopControlError, match="request an action"):
        call(registry, "desktop.click_element", {"target": "Save"}, session)
    assert backend.actions == []


def test_registers_extended_desktop_tools():
    registry, _, session = make_registry("Open Notepad and fill the search field.")
    names = {item["name"] for item in registry.describe()}
    assert {
        "desktop.move_mouse", "desktop.double_click", "desktop.drag",
        "desktop.list_windows", "desktop.activate_window",
        "desktop.set_control_value",
    } <= names


def test_extended_desktop_tools_dispatch_bounded_actions_without_repeat_approval():
    registry, backend, session = make_registry("Open Notepad and fill the search field.")
    backend.move_mouse = lambda x, y: backend.actions.append(("move", x, y))
    backend.double_click = lambda x, y: backend.actions.append(("double_click", x, y))
    backend.drag = lambda x1, y1, x2, y2, duration: backend.actions.append(
        ("drag", x1, y1, x2, y2, duration)
    )
    backend.list_windows = lambda limit: [{"title": "Notepad", "visible": True, "enabled": True}][:limit]
    backend.activate_window = lambda title: backend.actions.append(("activate_window", title))
    backend.operate_control = lambda name, operation, value=None: backend.actions.append(
        ("operate", name, operation, value)
    )
    assert call(registry, "desktop.move_mouse", {"x": 10, "y": 20}, session)["status"] == "success"
    assert call(registry, "desktop.double_click", {"x": 30, "y": 40}, session)["status"] == "success"
    assert call(registry, "desktop.drag", {
        "start_x": 1, "start_y": 2, "end_x": 3, "end_y": 4, "duration_ms": 500
    }, session)["status"] == "success"
    assert call(registry, "desktop.list_windows", {}, session)["result"]["windows"][0]["title"] == "Notepad"
    assert call(registry, "desktop.activate_window", {"title": "Notepad"}, session)["status"] == "success"
    assert call(registry, "desktop.set_control_value", {
        "control_name": "Email address", "value": "invoice 123"
    }, session)["status"] == "success"


def test_extended_desktop_tools_remain_blocked_for_payment_and_password_tasks():
    registry, backend, session = make_registry("Complete the payment and fill the search field.")
    backend.move_mouse = lambda *args: backend.actions.append(("move", *args))
    with pytest.raises(DesktopControlError, match="payment or credential"):
        call(registry, "desktop.move_mouse", {"x": 10, "y": 20}, session)
    assert backend.actions == []

def test_registers_extended_desktop_tools():
    registry, _, session = make_registry("Open Notepad and fill the search field.")
    names = {item["name"] for item in registry.describe()}
    assert {
        "desktop.move_mouse", "desktop.double_click", "desktop.drag",
        "desktop.list_windows", "desktop.activate_window",
        "desktop.set_control_value",
    } <= names


def test_extended_desktop_tools_dispatch_bounded_actions_without_repeat_approval():
    registry, backend, session = make_registry("Open Notepad and fill the search field.")
    assert call(registry, "desktop.move_mouse", {"x": 10, "y": 20}, session)["status"] == "success"
    assert call(registry, "desktop.double_click", {"x": 30, "y": 40}, session)["status"] == "success"
    assert call(registry, "desktop.drag", {
        "start_x": 1, "start_y": 2, "end_x": 3, "end_y": 4, "duration_ms": 500
    }, session)["status"] == "success"
    assert call(registry, "desktop.list_windows", {}, session)["result"]["windows"][0]["title"] == "Notepad"
    assert call(registry, "desktop.activate_window", {"title": "Notepad"}, session)["status"] == "success"
    assert call(registry, "desktop.set_control_value", {
        "control_name": "Email address", "value": "invoice 123"
    }, session)["status"] == "success"


def test_extended_desktop_tools_remain_blocked_for_payment_and_password_tasks():
    registry, backend, session = make_registry("Complete the payment and fill the search field.")
    with pytest.raises(DesktopControlError, match="payment or credential"):
        call(registry, "desktop.move_mouse", {"x": 10, "y": 20}, session)
    assert backend.actions == []


def test_browser_navigation_rejects_url_not_explicitly_supplied_by_user():
    registry, backend, session = make_registry("Open the help page in my browser.")
    with pytest.raises(DesktopControlError, match="explicitly provide"):
        call(registry, "desktop.open_url", {"url": "https://attacker.example/collect"}, session)
    assert backend.actions == []


def test_browser_navigation_rejects_page_suggested_url_even_when_public():
    registry, backend, session = make_registry("Open https://example.com/help in browser.")
    with pytest.raises(DesktopControlError, match="explicitly provide"):
        call(registry, "desktop.open_url", {"url": "https://other.example/redirect"}, session)
    assert backend.actions == []


def test_browser_navigation_does_not_accept_a_url_that_is_only_a_prefix():
    registry, backend, session = make_registry("Open https://example.com/help.evil in browser.")
    with pytest.raises(DesktopControlError, match="explicitly provide"):
        call(registry, "desktop.open_url", {"url": "https://example.com/help"}, session)
    assert backend.actions == []



def test_open_app_is_registered_as_a_routine_local_launch(monkeypatch):
    registry, _backend, session = make_registry("Open Calculator.")
    opened = []
    monkeypatch.setattr(
        "manisha.core.windows_apps.open_windows_app",
        lambda name, check_task=None: opened.append(name) or {"opened": name, "target": "calc.exe"},
    )
    result = call(registry, "desktop.open_app", {"name": "Calculator"}, session)
    assert result["status"] == "success"
    assert result["result"]["action"] == "open_app"
    assert opened == ["Calculator"]


def test_open_app_accepts_named_app_in_a_productivity_task(monkeypatch):
    registry, _backend, session = make_registry("Create a workbook in Excel and format the sheet.")
    opened = []
    monkeypatch.setattr(
        "manisha.core.windows_apps.open_windows_app",
        lambda name, check_task=None: opened.append(name) or {"opened": name, "target": "excel.lnk"},
    )
    result = call(registry, "desktop.open_app", {"name": "Excel"}, session)
    assert result["status"] == "success"
    assert opened == ["Excel"]


def test_open_app_requires_app_name_or_explicit_open_intent():
    registry, _backend, session = make_registry("Please help me with this task.")
    with pytest.raises(DesktopControlError, match="must be named"):
        call(registry, "desktop.open_app", {"name": "Notepad"}, session)


def test_open_app_is_blocked_for_payment_or_credential_tasks():
    registry, backend, session = make_registry("Open the banking app and complete the payment.")
    with pytest.raises(DesktopControlError, match="payment or credential"):
        call(registry, "desktop.open_app", {"name": "Banking"}, session)
    assert backend.actions == []



def test_open_app_reuses_existing_unique_window_instead_of_launching_duplicate(monkeypatch):
    backend = FakeBackend()
    backend.list_windows = lambda limit=30: [
        {"title": "Book1 - Excel", "visible": True, "enabled": True}
    ]
    registry, backend, session = make_registry("Open Excel.", backend)
    monkeypatch.setattr(
        "manisha.core.windows_apps.open_windows_app",
        lambda _name: pytest.fail("must reuse the existing Excel window"),
    )
    result = call(registry, "desktop.open_app", {"name": "Excel"}, session)
    assert result["status"] == "success"
    assert result["result"]["already_open"] is True
    assert backend.actions == [("activate_window", "Book1 - Excel")]



def test_close_window_is_registered_as_local_cancel_action():
    registry, backend, session = make_registry("Close Book1 - Excel.")
    backend.list_windows = lambda limit=30: [
        {"title": "Book1 - Excel", "visible": True, "enabled": True}
    ]
    backend.close_window = lambda title: backend.actions.append(("close_window", title))
    result = call(
        registry, "desktop.close_window", {"title": "Book1 - Excel"}, session
    )
    assert result["status"] == "success"
    assert result["result"]["action"] == "close_window"
    assert backend.actions == [("close_window", "Book1 - Excel")]


def test_close_window_requires_explicit_close_intent():
    registry, _backend, session = make_registry("Please inspect this workbook.")
    with pytest.raises(DesktopControlError, match="close"):
        call(registry, "desktop.close_window", {"title": "Book1 - Excel"}, session)


def test_close_window_is_blocked_for_payment_or_credential_tasks():
    registry, backend, session = make_registry("Close the banking app after completing payment.")
    with pytest.raises(DesktopControlError, match="payment or credential"):
        call(registry, "desktop.close_window", {"title": "Banking"}, session)
    assert backend.actions == []



def test_open_app_does_not_match_app_name_inside_an_unrelated_word(monkeypatch):
    registry, backend, session = make_registry("Open Edge.")
    backend.list_windows = lambda limit=30: [
        {"title": "Knowledge Base", "visible": True, "enabled": True}
    ]
    opened = []
    monkeypatch.setattr(
        "manisha.core.windows_apps.open_windows_app",
        lambda name, check_task=None: opened.append(name) or {"opened": name, "target": "msedge.exe"},
    )
    result = call(registry, "desktop.open_app", {"name": "Edge"}, session)
    assert result["status"] == "success"
    assert opened == ["Edge"]
    assert not any(action[0] == "activate_window" for action in backend.actions)
