"""Regression tests for the FreeFall-derived Windows input backend.

These tests use a fake Win32 dispatcher; they never inject input into a real desktop.
"""
import ctypes

import pytest

from manisha.core.freefall_compat import OSEvent
from manisha.core.freefall_windows import (
    INPUT, OUR_TAG, WindowsBackend, normalize_absolute, typing_clusters,
)
from manisha.core.freefall_compat import type_chunks


def test_input_structure_matches_win32_pointer_width():
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(INPUT) == expected


def test_virtual_screen_coordinates_support_negative_monitor_origins():
    assert normalize_absolute(-1920, 0, -1920, 0, 3840, 1080) == (0, 0)
    assert normalize_absolute(1919, 1079, -1920, 0, 3840, 1080) == (65535, 65535)


def test_virtual_screen_coordinates_reject_degenerate_dimensions():
    with pytest.raises(ValueError):
        normalize_absolute(0, 0, 0, 0, 1, 1080)


def make_backend():
    backend = WindowsBackend.__new__(WindowsBackend)
    backend._user32 = type("FakeUser32", (), {
        "MapVirtualKeyW": staticmethod(lambda vk, mode: 30),
        "GetSystemMetrics": staticmethod(lambda index: {
            76: -1920, 77: 0, 78: 3840, 79: 1080
        }[index]),
    })()
    backend._held_vks = set()
    sent = []

    def send_input(count, batch, size):
        sent.append([batch[i] for i in range(count)])
        return count

    backend._user32.SendInput = send_input
    backend._dispatch = lambda events: sent.append(list(events))
    return backend, sent


def test_mouse_move_is_absolute_virtual_desktop_and_tagged():
    backend, sent = make_backend()
    events = backend._move_inputs(-1920, 0)
    event = events[0]
    assert event.type == 0
    assert event.mi.dwFlags == (
        0x0001 | 0x8000 | 0x4000
    )
    assert event.mi.dx == 0 and event.mi.dy == 0
    assert event.mi.dwExtraInfo == OUR_TAG


def test_key_events_use_windows_virtual_keys_and_agent_tag():
    backend, _ = make_backend()
    down = backend._vk_inputs(0x11, up=False)[0]
    up = backend._vk_inputs(0x11, up=True)[0]
    assert down.type == 1 and down.ki.wVk == 0x11
    assert up.ki.dwFlags & 0x0002
    assert down.ki.dwExtraInfo == OUR_TAG
    assert backend._vk_inputs(0x5B, up=False)[0].ki.dwFlags & 0x0001


def test_key_map_covers_manisha_modifier_aliases():
    from manisha.core.freefall_windows import VK_NAMES
    assert VK_NAMES["control"] == 0xA2
    assert VK_NAMES["option"] == 0xA4
    assert VK_NAMES["cmd"] == 0x5B
    assert VK_NAMES["f10"] == 0x79
    assert VK_NAMES["f11"] == 0x7A


def test_typing_clusters_keep_combining_marks_hindi_matras_and_emoji_together():
    assert typing_clusters("e\u0301") == ["e\u0301"]
    assert typing_clusters("कि") == ["कि"]
    assert typing_clusters("👩‍💻") == ["👩‍💻"]
    assert typing_clusters("🇮🇳") == ["🇮🇳"]


def test_unicode_event_encodes_non_bmp_text_as_utf16_surrogate_pair():
    backend, sent = make_backend()
    backend._foreground_hkl = lambda: None
    backend._caps_lock_on = lambda: False
    backend._modifier_held = lambda event: False
    backend.post(OSEvent("unicode", text="😀"))
    assert len(sent) == 1
    events = sent[0]
    assert len(events) == 4
    assert [event.ki.wScan for event in events] == [0xD83D, 0xD83D, 0xDE00, 0xDE00]
    assert all(event.ki.dwFlags & 0x0004 for event in events)


def test_scroll_uses_vertical_and_horizontal_wheel_units():
    backend, sent = make_backend()
    backend.post(OSEvent("scroll", dx=2, dy=-3))
    assert len(sent) == 1
    events = sent[0]
    assert [event.mi.dwFlags for event in events] == [0x0800, 0x1000]
    assert [event.mi.mouseData for event in events] == [(-360) & 0xFFFFFFFF, (-240) & 0xFFFFFFFF]


def test_sendinput_partial_batch_is_reported(monkeypatch):
    monkeypatch.setattr("manisha.core.freefall_windows.ctypes.get_last_error", lambda: 5, raising=False)
    backend, _ = make_backend()
    backend._user32.SendInput = lambda count, batch, size: count - 1
    with pytest.raises(OSError, match="SendInput failed"):
        WindowsBackend._dispatch(backend, [INPUT(), INPUT()])



def test_type_chunks_respect_utf16_limit_without_splitting_emoji_or_hindi_glyphs():
    text = "👩‍💻" + "कि" * 20 + "a" * 33
    chunks = type_chunks(text, limit=32)
    assert "".join(chunks) == text
    assert all(sum(2 if ord(ch) > 0xFFFF else 1 for ch in chunk) <= 32 for chunk in chunks)
    assert chunks[0].startswith("👩‍💻")
    assert all(not chunk.endswith("क") for chunk in chunks[:-1])


def test_type_chunks_split_long_ascii_text_at_bounded_utf16_units():
    assert type_chunks("a" * 33, limit=32) == ["a" * 32, "a"]
