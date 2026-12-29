import io

import pytest

from manisha.core.screen_capture import capture_screen


class FakeImage:
    size = (1920, 1080)

    def save(self, stream, format):
        assert format == "PNG"
        stream.write(b"fake-png-data")


def test_screen_capture_requires_explicit_consent_before_capture():
    called = []

    def grab():
        called.append(True)
        return FakeImage()

    with pytest.raises(PermissionError):
        capture_screen(consent=False, image_grabber=grab)

    assert called == []


def test_screen_capture_returns_in_memory_png_and_dimensions():
    result = capture_screen(consent=True, image_grabber=FakeImage)

    assert result["format"] == "PNG"
    assert result["width"] == 1920
    assert result["height"] == 1080
    assert result["image_bytes"] == b"fake-png-data"
    assert isinstance(result["image_bytes"], bytes)


def test_screen_capture_rejects_empty_capture():
    with pytest.raises(RuntimeError, match="empty"):
        capture_screen(consent=True, image_grabber=lambda: None)
