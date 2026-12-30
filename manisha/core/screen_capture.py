"""Explicit-consent, memory-only screen capture helpers."""
from io import BytesIO

from manisha.core.native_runtime import analyze_rgb_buffer

MAX_CAPTURE_PIXELS = 64 * 1024 * 1024
ANALYSIS_MAX_WIDTH = 1920
ANALYSIS_MAX_HEIGHT = 1080


def capture_screen(*, consent=False, image_grabber=None):
    """Capture a PNG after explicit consent and optionally analyze a small RGB copy.

    The screenshot and native analysis buffers remain in memory. Native analysis
    is optional: an absent, incompatible or failing DLL never blocks the safe
    Pillow capture/preview path. The original PNG is not downscaled.
    """
    if consent is not True:
        raise PermissionError("Screen capture requires explicit user consent.")
    if image_grabber is None:
        try:
            from PIL import ImageGrab
        except ImportError as exc:
            raise RuntimeError(
                "Screen capture is unavailable. Install the Pillow dependency."
            ) from exc
        image_grabber = lambda: ImageGrab.grab(all_screens=True)
    try:
        image = image_grabber()
        if image is None:
            raise RuntimeError("Screen capture returned an empty image.")
        size = image.size
        if (not isinstance(size, (tuple, list)) or len(size) != 2
                or any(isinstance(value, bool) or not isinstance(value, int)
                       for value in size)):
            raise RuntimeError("Screen capture returned invalid image dimensions.")
        width, height = size
        if width <= 0 or height <= 0:
            raise RuntimeError("Screen capture returned an empty image.")
        if width * height > MAX_CAPTURE_PIXELS:
            raise RuntimeError("Screen capture exceeds the 64-megapixel safety limit.")
        output = BytesIO()
        image.save(output, format="PNG")
        image_bytes = output.getvalue()
        if not image_bytes:
            raise RuntimeError("Screen capture returned an empty image.")
        image_analysis = None
        try:
            scale = min(1.0, ANALYSIS_MAX_WIDTH / width,
                        ANALYSIS_MAX_HEIGHT / height)
            sample_size = (max(1, int(width * scale)),
                           max(1, int(height * scale)))
            sample = image.resize(sample_size) if sample_size != (width, height) else image
            rgb = sample.convert("RGB")
            image_analysis = analyze_rgb_buffer(
                rgb.tobytes(), sample_size[0], sample_size[1], 3
            )
            if image_analysis is not None:
                image_analysis = {
                    **image_analysis,
                    "sample_width": sample_size[0],
                    "sample_height": sample_size[1],
                }
        except Exception:
            image_analysis = None
        return {
            "format": "PNG", "width": width, "height": height,
            "image_bytes": image_bytes, "image_analysis": image_analysis,
        }
    except (PermissionError, RuntimeError):
        raise
    except Exception as exc:
        raise RuntimeError("Could not capture the screen.") from exc



def capture_active_window(*, consent=False, window_provider=None, image_grabber=None):
    """Capture only the active window after explicit consent.

    The provider returns either a four-item bounds sequence or an object with
    left/top/right/bottom attributes. The image is still memory-only and follows
    the same size limits and optional native analysis path as full-screen capture.
    """
    if consent is not True:
        raise PermissionError("Active-window capture requires explicit user consent.")
    if window_provider is None:
        try:
            from pywinauto import Desktop
        except ImportError as exc:
            raise RuntimeError("Active-window capture requires Windows UI Automation.") from exc

        def window_provider():
            return Desktop(backend="uia").get_active().rectangle()

    try:
        rect = window_provider()
        if isinstance(rect, (tuple, list)) and len(rect) == 4:
            bounds = tuple(rect)
        else:
            bounds = (rect.left, rect.top, rect.right, rect.bottom)
        if (any(isinstance(value, bool) or not isinstance(value, int) for value in bounds)
                or bounds[2] <= bounds[0] or bounds[3] <= bounds[1]):
            raise RuntimeError("Active window returned invalid screen bounds.")
        width = bounds[2] - bounds[0]
        height = bounds[3] - bounds[1]
        if width * height > MAX_CAPTURE_PIXELS:
            raise RuntimeError("Active window exceeds the 64-megapixel safety limit.")
        if image_grabber is None:
            try:
                from PIL import ImageGrab
            except ImportError as exc:
                raise RuntimeError("Active-window capture requires the Pillow dependency.") from exc
            image_grabber = lambda **kwargs: ImageGrab.grab(**kwargs)
        captured = capture_screen(
            consent=True,
            image_grabber=lambda: image_grabber(bbox=bounds, all_screens=True),
        )
        captured["capture_scope"] = "active_window"
        captured["window_bounds"] = list(bounds)
        return captured
    except (PermissionError, RuntimeError):
        raise
    except Exception as exc:
        raise RuntimeError("Could not capture the active window.") from exc
