from types import SimpleNamespace

import pytest

from manisha.core.freefall_adapter import FreeFallInputAdapter


class FakeBackend:
    def __init__(self):
        self.events = []
        self.fail_on_kind = None

    def post(self, event):
        self.events.append(event)
        if event.kind == self.fail_on_kind:
            raise RuntimeError("simulated input failure")


def test_click_posts_mouse_down_and_up_at_requested_point():
    backend = FakeBackend()
    adapter = FreeFallInputAdapter(backend=backend)
    adapter.click(120, 240)
    assert [(e.kind, e.x, e.y) for e in backend.events] == [
        ("mouse_down", 120, 240), ("mouse_up", 120, 240)
    ]


def test_shortcut_uses_freefall_windows_key_names_and_releases_in_reverse_order():
    backend = FakeBackend()
    adapter = FreeFallInputAdapter(backend=backend)
    adapter.press_key("ctrl+shift+s")
    assert [(e.kind, e.key) for e in backend.events] == [
        ("key_down", "control"), ("key_down", "shift"),
        ("key_down", "s"), ("key_up", "s"),
        ("key_up", "shift"), ("key_up", "control")
    ]


def test_manisha_delete_and_backspace_aliases_match_windows_semantics():
    backend = FakeBackend()
    adapter = FreeFallInputAdapter(backend=backend)
    adapter.press_key("delete")
    adapter.press_key("backspace")
    assert [e.key for e in backend.events if e.kind == "key_down"] == [
        "forwarddelete", "delete"
    ]


def test_unicode_text_is_passed_to_freefall_grapheme_aware_backend():
    backend = FakeBackend()
    adapter = FreeFallInputAdapter(backend=backend)
    adapter.type_text("नमस्ते 👩‍💻")
    assert len(backend.events) == 1
    assert backend.events[0].kind == "unicode"
    assert backend.events[0].text == "नमस्ते 👩‍💻"


def test_drag_always_releases_mouse_button_when_motion_fails():
    backend = FakeBackend()
    adapter = FreeFallInputAdapter(backend=backend)
    backend.fail_on_kind = "mouse_move"
    with pytest.raises(RuntimeError, match="simulated"):
        adapter.drag(0, 0, 100, 100, 0.05)
    assert backend.events[0].kind == "mouse_down"
    assert backend.events[1].kind == "mouse_move"
    assert backend.events[-1].kind == "mouse_up"


def test_scroll_preserves_pyautogui_positive_up_convention():
    backend = FakeBackend()
    adapter = FreeFallInputAdapter(backend=backend)
    adapter.scroll(4)
    adapter.scroll(-3)
    assert [event.dy for event in backend.events] == [4, -3]


def test_release_all_releases_only_agent_held_keys_and_buttons():
    backend = FakeBackend()
    adapter = FreeFallInputAdapter(backend=backend)
    adapter._held_keys.update({"control", "shift"})
    adapter._held_buttons.add("left")
    adapter.release_all_inputs()
    released = [(event.kind, event.key, event.button) for event in backend.events]
    assert ("key_up", "control", "left") in released
    assert ("key_up", "shift", "left") in released
    assert ("mouse_up", None, "left") in released
    assert not any(event.kind == "mouse_up" and event.button in {"middle", "right"} for event in backend.events)


def test_release_all_does_not_release_user_owned_inputs():
    backend = FakeBackend()
    adapter = FreeFallInputAdapter(backend=backend)
    adapter.release_all_inputs()
    assert backend.events == []



def test_click_releases_button_if_task_stops_immediately_after_mouse_down():
    backend = FakeBackend()

    class StopAfterSecondCheck:
        def __init__(self):
            self.checks = 0
        def raise_if_stopped(self):
            self.checks += 1
            if self.checks == 2:
                raise RuntimeError("emergency_stop")

    adapter = FreeFallInputAdapter(backend=backend)
    adapter.bind_task_session(StopAfterSecondCheck())
    with pytest.raises(RuntimeError, match="emergency_stop"):
        adapter.click(20, 30)
    assert [event.kind for event in backend.events] == ["mouse_down", "mouse_up"]


def test_press_key_releases_modifiers_when_task_stops_after_key_down():
    backend = FakeBackend()

    class StopAfterKeyDown:
        def __init__(self):
            self.checks = 0
        def raise_if_stopped(self):
            self.checks += 1
            if self.checks == 3:
                raise RuntimeError("emergency_stop")

    adapter = FreeFallInputAdapter(backend=backend)
    adapter.bind_task_session(StopAfterKeyDown())
    with pytest.raises(RuntimeError, match="emergency_stop"):
        adapter.press_key("ctrl+s")
    assert any(event.kind == "key_up" and event.key == "control" for event in backend.events)


def test_windows_desktop_backend_uses_the_integrated_freefall_adapter():
    from manisha.core.desktop_control import WindowsDesktopBackend

    class Active:
        def is_active(self):
            return True

    class Adapter:
        def __init__(self):
            self.actions = []
            self.session = None
        def bind_task_session(self, session):
            self.session = session
        def click(self, x, y):
            self.actions.append(("click", x, y))

    backend = WindowsDesktopBackend.__new__(WindowsDesktopBackend)
    backend._input_adapter = Adapter()
    backend.screen_bounds = lambda: (0, 0, 100, 100)
    backend.bind_task_session(Active())
    backend.click(12, 34)
    assert backend._input_adapter.session is not None
    assert backend._input_adapter.actions == [("click", 12, 34)]



def test_stop_before_key_down_does_not_release_a_user_held_key():
    backend = FakeBackend()

    class AlreadyStopped:
        def raise_if_stopped(self):
            raise RuntimeError("emergency_stop")

    adapter = FreeFallInputAdapter(backend=backend)
    adapter.bind_task_session(AlreadyStopped())
    with pytest.raises(RuntimeError, match="emergency_stop"):
        adapter.press_key("ctrl+s")
    assert backend.events == []


def test_scroll_stops_after_first_bounded_chunk_when_task_is_cancelled():
    backend = FakeBackend()

    class StopAfterFirstChunk:
        def __init__(self):
            self.checks = 0

        def raise_if_stopped(self):
            self.checks += 1
            if self.checks == 3:
                raise RuntimeError("emergency_stop")

    adapter = FreeFallInputAdapter(backend=backend)
    adapter.bind_task_session(StopAfterFirstChunk())
    with pytest.raises(RuntimeError, match="emergency_stop"):
        adapter.scroll(25)
    assert [(event.kind, event.dy) for event in backend.events] == [("scroll", 10)]


def test_drag_releases_mouse_when_task_stops_during_motion():
    backend = FakeBackend()

    class StopAfterMouseDown:
        def __init__(self):
            self.checks = 0

        def raise_if_stopped(self):
            self.checks += 1
            if self.checks == 3:
                raise RuntimeError("emergency_stop")

    adapter = FreeFallInputAdapter(backend=backend)
    adapter.bind_task_session(StopAfterMouseDown())
    with pytest.raises(RuntimeError, match="emergency_stop"):
        adapter.drag(0, 0, 100, 100, 0.1)
    assert [event.kind for event in backend.events] == ["mouse_down", "mouse_up"]
