"""Safe, bounded drawing of local object detections on camera previews."""
import math

from PIL import Image, ImageDraw


_MAX_DETECTIONS = 100
_MAX_LABEL_LENGTH = 48
_BOX_COLOR = (53, 201, 154)
_TEXT_COLOR = (255, 255, 255)
_TEXT_BACKGROUND = (16, 20, 29)


def _finite_number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def draw_detection_overlay(image, detections):
    """Return a copy of a PIL image with bounded boxes and labels overlaid.

    Detection coordinates are in source-image pixels. Malformed detection
    records are ignored so a bad model output cannot break the camera preview.
    """
    if not isinstance(image, Image.Image):
        raise ValueError("Expected a PIL image for the vision overlay.")
    rendered = image.copy()
    if not isinstance(detections, (list, tuple)):
        return rendered

    width, height = rendered.size
    if width <= 0 or height <= 0:
        return rendered
    draw = ImageDraw.Draw(rendered)

    for item in detections[:_MAX_DETECTIONS]:
        if not isinstance(item, dict):
            continue
        label = item.get("label")
        confidence = item.get("confidence")
        track_id = item.get("track_id")
        box = item.get("box")
        if (
            not isinstance(label, str)
            or not label.strip()
            or len(label.strip()) > _MAX_LABEL_LENGTH
        ):
            continue
        if not _finite_number(confidence) or not 0 <= confidence <= 1:
            continue
        if isinstance(track_id, bool) or not isinstance(track_id, int) or track_id < 0:
            continue
        if not isinstance(box, (list, tuple)) or len(box) != 4:
            continue
        if not all(_finite_number(value) for value in box):
            continue

        x1, y1, x2, y2 = (int(round(value)) for value in box)
        x1, x2 = max(0, min(width - 1, x1)), max(0, min(width - 1, x2))
        y1, y2 = max(0, min(height - 1, y1)), max(0, min(height - 1, y2))
        if x2 <= x1 or y2 <= y1:
            continue

        draw.rectangle((x1, y1, x2, y2), outline=_BOX_COLOR, width=3)
        caption = f"{label.strip()[:_MAX_LABEL_LENGTH]} · #{track_id} · {confidence:.0%}"
        try:
            text_bounds = draw.textbbox((0, 0), caption)
            text_width = text_bounds[2] - text_bounds[0]
            text_height = text_bounds[3] - text_bounds[1]
        except AttributeError:
            text_width, text_height = draw.textsize(caption)
        text_top = max(0, y1 - text_height - 6)
        text_right = min(width - 1, x1 + text_width + 8)
        draw.rectangle(
            (x1, text_top, text_right, min(height - 1, text_top + text_height + 5)),
            fill=_TEXT_BACKGROUND,
        )
        draw.text((x1 + 4, text_top + 2), caption, fill=_TEXT_COLOR)

    return rendered
