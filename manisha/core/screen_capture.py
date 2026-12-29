"""Explicit-consent, memory-only screen capture helpers."""
from io import BytesIO


def capture_screen(*, consent=False, image_grabber=None):
    """Capture the desktop to PNG bytes only after explicit user consent.

    The function never writes a screenshot to disk. The caller is responsible
    for obtaining consent immediately before calling it and for deciding
    whether the returned image may be shared with a configured AI provider.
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
        width, height = image.size
        if width <= 0 or height <= 0:
            raise RuntimeError("Screen capture returned an empty image.")
        output = BytesIO()
        image.save(output, format="PNG")
        image_bytes = output.getvalue()
        if not image_bytes:
            raise RuntimeError("Screen capture returned an empty image.")
        return {
            "format": "PNG",
            "width": int(width),
            "height": int(height),
            "image_bytes": image_bytes,
        }
    except (PermissionError, RuntimeError):
        raise
    except Exception as exc:
        raise RuntimeError("Could not capture the screen.") from exc
