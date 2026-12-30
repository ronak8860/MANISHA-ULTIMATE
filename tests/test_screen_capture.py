import pytest

import manisha.core.screen_capture as screen_capture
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
    assert result["image_analysis"] is None


def test_screen_capture_rejects_empty_capture():
    with pytest.raises(RuntimeError, match="empty"):
        capture_screen(consent=True, image_grabber=lambda: None)


def test_screen_capture_uses_native_analysis_on_bounded_rgb_sample(monkeypatch):
    class AnalyzableImage(FakeImage):
        def __init__(self):
            self.size = (3840, 2160)
            self.converted = None
            self.resized = None
        def resize(self, size):
            self.resized = size
            sample = AnalyzableImage()
            sample.size = size
            return sample
        def convert(self, mode):
            self.converted = mode
            return self
        def tobytes(self):
            return bytes([255, 0, 0] * self.size[0] * self.size[1])
    image = AnalyzableImage()
    observed = {}
    def analyze(pixels, width, height, channels):
        observed.update(width=width, height=height, channels=channels,
                        byte_count=len(pixels))
        return {"mean_luminance": 76, "min_luminance": 76,
                "max_luminance": 76, "engine": "cpp"}
    monkeypatch.setattr(screen_capture, "analyze_rgb_buffer", analyze)
    result = capture_screen(consent=True, image_grabber=lambda: image)
    assert image.resized == (1920, 1080)
    assert image.converted is None
    assert result["image_analysis"] == {
        "mean_luminance": 76, "min_luminance": 76, "max_luminance": 76,
        "engine": "cpp", "sample_width": 1920, "sample_height": 1080,
    }
    assert observed == {"width": 1920, "height": 1080, "channels": 3,
                        "byte_count": 1920 * 1080 * 3}


def test_screen_capture_native_analysis_failure_keeps_png_preview(monkeypatch):
    class AnalyzableImage(FakeImage):
        def convert(self, mode):
            return self
        def tobytes(self):
            return b"\x00\x00\x00"
    monkeypatch.setattr(
        screen_capture, "analyze_rgb_buffer",
        lambda *args: (_ for _ in ()).throw(RuntimeError("native DLL unavailable")),
    )
    result = capture_screen(consent=True, image_grabber=AnalyzableImage)
    assert result["image_bytes"] == b"fake-png-data"
    assert result["image_analysis"] is None


def test_screen_capture_rejects_oversized_or_invalid_dimensions():
    class OversizedImage(FakeImage):
        size = (9000, 9000)
    class InvalidImage(FakeImage):
        size = (True, 100)
    with pytest.raises(RuntimeError, match="64-megapixel"):
        capture_screen(consent=True, image_grabber=OversizedImage)
    with pytest.raises(RuntimeError, match="invalid image dimensions"):
        capture_screen(consent=True, image_grabber=InvalidImage)


def test_active_window_capture_requires_consent_before_window_inspection():
    calls = []
    with pytest.raises(PermissionError):
        screen_capture.capture_active_window(
            consent=False,
            window_provider=lambda: calls.append("inspected") or (0, 0, 10, 10),
            image_grabber=lambda **kwargs: calls.append("captured"),
        )
    assert calls == []


def test_active_window_capture_uses_only_the_selected_window_bounds():
    observed = {}
    class WindowRect:
        left, top, right, bottom = 120, 80, 920, 680

    def grabber(*, bbox):
        observed["bbox"] = bbox
        return FakeImage()

    result = screen_capture.capture_active_window(
        consent=True,
        window_provider=lambda: WindowRect(),
        image_grabber=grabber,
    )
    assert observed["bbox"] == (120, 80, 920, 680)
    assert result["capture_scope"] == "active_window"
    assert result["window_bounds"] == [120, 80, 920, 680]
    assert result["image_bytes"] == b"fake-png-data"


@pytest.mark.parametrize("bounds", [
    (0, 0, 0, 100),
    (0, 0, 100, 0),
    (0, 0, -1, 10),
    (0, 0, True, 10),
    (0, 0, 9000, 9000),
])
def test_active_window_capture_rejects_invalid_or_oversized_bounds(bounds):
    calls = []
    with pytest.raises(RuntimeError):
        screen_capture.capture_active_window(
            consent=True,
            window_provider=lambda: bounds,
            image_grabber=lambda **kwargs: calls.append(kwargs) or FakeImage(),
        )
    assert calls == []
