import pytest

from manisha.core.desktop_control import DesktopControlError, DesktopController


class FakeBackend:
    def __init__(self, controls=None):
        self.controls = controls if controls is not None else [
            {"name": "Save", "control_type": "Button", "rect": [10, 20, 90, 50], "visible": True, "enabled": True},
            {"name": "Cancel", "control_type": "Button", "rect": [100, 20, 180, 50], "visible": True, "enabled": True},
        ]
        self.clicked = []

    def screen_size(self):
        return 1200, 800

    def inspect_controls(self, query=None, limit=40):
        controls = self.controls
        if query:
            controls = [item for item in controls if query.casefold() in item["name"].casefold()]
        return controls[:limit]

    def click_control(self, name):
        matches = [item for item in self.controls if item["name"].casefold() == name.casefold()]
        if len(matches) != 1:
            raise DesktopControlError("Control name is missing or ambiguous.")
        item = matches[0]
        if not item["visible"] or not item["enabled"]:
            raise DesktopControlError("Control is not visible and enabled.")
        self.clicked.append(item["name"])


class ActiveSession:
    def is_active(self):
        return True


def make_controller(backend=None, **kwargs):
    return DesktopController(
        backend or FakeBackend(),
        task_session=ActiveSession(),
        full_control_enabled=True,
        **kwargs,
    )


def test_inspects_accessible_controls_without_exposing_field_values():
    backend = FakeBackend()
    result = make_controller(backend).inspect_controls()
    assert result == backend.controls
    assert all("value" not in item for item in result)


def test_inspection_can_filter_by_accessible_name():
    result = make_controller().inspect_controls("sav")
    assert [item["name"] for item in result] == ["Save"]


def test_clicks_unique_visible_enabled_control_by_accessible_name():
    backend = FakeBackend()
    make_controller(backend).click_control("Save")
    assert backend.clicked == ["Save"]


@pytest.mark.parametrize("controls", [
    [{"name": "Save", "control_type": "Button", "rect": [0, 0, 20, 20], "visible": True, "enabled": True},
     {"name": "Save", "control_type": "Button", "rect": [30, 0, 50, 20], "visible": True, "enabled": True}],
    [],
])
def test_refuses_missing_or_ambiguous_accessible_names(controls):
    backend = FakeBackend(controls)
    with pytest.raises(DesktopControlError, match="missing or ambiguous"):
        make_controller(backend).click_control("Save")
    assert backend.clicked == []


def test_refuses_hidden_or_disabled_controls():
    for visible, enabled in [(False, True), (True, False)]:
        backend = FakeBackend([{
            "name": "Save", "control_type": "Button", "rect": [0, 0, 20, 20],
            "visible": visible, "enabled": enabled,
        }])
        with pytest.raises(DesktopControlError, match="visible and enabled"):
            make_controller(backend).click_control("Save")
        assert backend.clicked == []


def test_rejects_blank_or_oversized_control_target():
    desktop = make_controller()
    with pytest.raises(DesktopControlError):
        desktop.click_control(" ")
    with pytest.raises(DesktopControlError):
        desktop.click_control("x" * 121)


def test_ui_automation_actions_still_require_full_control_and_active_task():
    backend = FakeBackend()
    disabled = DesktopController(backend, task_session=ActiveSession(), full_control_enabled=False)
    with pytest.raises(DesktopControlError, match="Full Control Mode"):
        disabled.inspect_controls()
    inactive = DesktopController(backend, task_session=None, full_control_enabled=True)
    with pytest.raises(DesktopControlError, match="active task"):
        inactive.click_control("Save")
    stopped = make_controller(backend, emergency_stopped=True)
    with pytest.raises(DesktopControlError, match="Emergency Stop"):
        stopped.inspect_controls()
    assert backend.clicked == []
