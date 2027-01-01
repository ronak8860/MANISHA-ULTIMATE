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
    assert backend.events[0].kind == "mouse_move"
    assert backend.events[1].kind == "mouse_down"
    assert backend.events[-1].kind == "mouse_up"


def test_scroll_preserves_pyautogui_positive_up_convention():
    backend = FakeBackend()
    adapter = FreeFallInputAdapter(backend=backend)
    adapter.scroll(4)
    adapter.scroll(-3)
    assert [event.dy for event in backend.events] == [4, -3]


def test_release_all_attempts_all_mouse_buttons_and_modifiers_after_stop():
    backend = FakeBackend()
    adapter = FreeFallInputAdapter(backend=backend)
    adapter.release_all_inputs()
    released = [(event.kind, event.key, event.button) for event in backend.events]
    assert ("key_up", "control", "left") in released
    assert ("key_up", "shift", "left") in released
    assert ("mouse_up", None, "left") in released
    assert ("mouse_up", None, "middle") in released
    assert ("mouse_up", None, "right") in released
