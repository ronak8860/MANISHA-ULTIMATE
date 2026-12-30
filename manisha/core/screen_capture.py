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
