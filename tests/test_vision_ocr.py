from io import BytesIO

import pytest
from PIL import Image

from manisha.core.vision_ocr import VisionOCRError, extract_visible_text


def _png_bytes(size=(24, 16)):
    stream = BytesIO()
    Image.new("RGB", size, "white").save(stream, format="PNG")
    return stream.getvalue()


def test_ocr_extracts_bounded_text_from_an_in_memory_image():
    result = extract_visible_text(
        _png_bytes(),
        ocr_engine=lambda image, language: "  BOX 123\nMODEL ABC\x00  ",
    )
    assert result == {
        "text": "BOX 123\nMODEL ABC",
        "language": "eng",
        "truncated": False,
    }


def test_ocr_rejects_invalid_image_and_oversized_payload(monkeypatch):
    with pytest.raises(VisionOCRError, match="PNG or JPEG"):
        extract_visible_text(b"not-image")
    import manisha.core.vision_ocr as vision_ocr
    monkeypatch.setattr(vision_ocr, "MAX_OCR_IMAGE_BYTES", 8)
    with pytest.raises(VisionOCRError, match="size limit"):
        extract_visible_text(_png_bytes())


@pytest.mark.parametrize("language", ["", "fra", "eng+hin+fra", None])
def test_ocr_rejects_unsupported_language(language):
    with pytest.raises(VisionOCRError, match="language"):
        extract_visible_text(_png_bytes(), language=language)


def test_ocr_rejects_oversized_image_dimensions(monkeypatch):
    import manisha.core.vision_ocr as vision_ocr
    monkeypatch.setattr(vision_ocr, "MAX_OCR_PIXELS", 100)
    with pytest.raises(VisionOCRError, match="pixel"):
        extract_visible_text(_png_bytes((11, 10)))


def test_ocr_caps_text_and_marks_truncation():
    result = extract_visible_text(
        _png_bytes(),
        ocr_engine=lambda image, language: "A" * 5000,
    )
    assert len(result["text"]) == 4000
    assert result["truncated"] is True


def test_ocr_reports_missing_optional_engine():
    def missing_engine(image, language):
        raise ImportError("pytesseract missing")
    with pytest.raises(VisionOCRError, match="OCR engine"):
        extract_visible_text(_png_bytes(), ocr_engine=missing_engine)
