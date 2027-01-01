from PIL import Image, ImageChops

from manisha.core.vision_overlay import draw_detection_overlay


def test_overlay_draws_bounding_boxes_and_object_labels_without_mutating_source():
    source = Image.new("RGB", (100, 80), "black")
    original = source.copy()
    result = draw_detection_overlay(source, [{
        "label": "bottle", "confidence": 0.91,
        "box": [10, 12, 50, 60], "track_id": 7,
    }])

    assert result is not source
    assert ImageChops.difference(source, original).getbbox() is None
    assert ImageChops.difference(source, result).getbbox() is not None
    assert result.getpixel((10, 20)) != source.getpixel((10, 20))
    assert result.getpixel((30, 12)) != source.getpixel((30, 12))


def test_overlay_scales_and_clamps_boxes_to_preview_dimensions():
    source = Image.new("RGB", (200, 100), "black")
    result = draw_detection_overlay(source, [{
        "label": "car", "confidence": 0.8,
        "box": [-20, 10, 500, 80], "track_id": 1,
    }])

    assert result.getpixel((0, 40)) != source.getpixel((0, 40))
    assert result.getpixel((199, 40)) != source.getpixel((199, 40))


def test_overlay_ignores_malformed_detections_and_caps_work():
    source = Image.new("RGB", (80, 60), "black")
    detections = [
        None,
        {"label": "x" * 1000, "confidence": 0.9, "box": [1, 1, 20, 20], "track_id": 1},
        {"label": "bad", "confidence": float("nan"), "box": [1, 1, 20, 20], "track_id": 2},
        {"label": "bad", "confidence": 0.9, "box": [20, 20, 1, 1], "track_id": 3},
    ]
    result = draw_detection_overlay(source, detections)
    assert ImageChops.difference(source, result).getbbox() is None


def test_overlay_rejects_non_image_input():
    import pytest

    with pytest.raises(ValueError, match="PIL image"):
        draw_detection_overlay(b"not-an-image", [])
