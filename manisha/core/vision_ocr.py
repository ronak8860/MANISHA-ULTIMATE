"""Bounded, local-only OCR for a user-approved live camera frame."""
from io import BytesIO
import math

from PIL import Image, ImageOps


MAX_OCR_IMAGE_BYTES = 2 * 1024 * 1024
MAX_OCR_PIXELS = 16_000_000
MAX_OCR_TEXT_CHARS = 4_000
_ALLOWED_LANGUAGES = {"eng", "hin", "eng+hin"}
_JPEG_SIGNATURE = b"\xff\xd8\xff"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class VisionOCRError(RuntimeError):
    """A safe, user-displayable local OCR error."""


def extract_visible_text(image_bytes, *, language="eng", ocr_engine=None):
    """Recognize text from one in-memory PNG/JPEG without network or disk I/O."""
    if not isinstance(image_bytes, bytes) or not (
        image_bytes.startswith(_JPEG_SIGNATURE) or image_bytes.startswith(_PNG_SIGNATURE)
    ):
        raise VisionOCRError("OCR requires a valid PNG or JPEG image.")
    if len(image_bytes) > MAX_OCR_IMAGE_BYTES:
        raise VisionOCRError("OCR image exceeds the 2 MB size limit.")
    if not isinstance(language, str) or language not in _ALLOWED_LANGUAGES:
        raise VisionOCRError("OCR language must be eng, hin or eng+hin.")

    try:
        with Image.open(BytesIO(image_bytes)) as opened:
            width, height = opened.size
            if (not isinstance(width, int) or not isinstance(height, int)
                    or width <= 0 or height <= 0 or width * height > MAX_OCR_PIXELS):
                raise VisionOCRError("OCR image exceeds the 16 megapixel safety limit.")
            image = ImageOps.exif_transpose(opened).convert("RGB")
    except VisionOCRError:
        raise
    except Exception as exc:
        raise VisionOCRError("OCR could not decode the supplied image.") from exc

    try:
        if ocr_engine is None:
            import pytesseract
            recognized = pytesseract.image_to_string(image, lang=language, config="--psm 6")
        else:
            if not callable(ocr_engine):
                raise VisionOCRError("OCR engine adapter must be callable.")
            recognized = ocr_engine(image, language)
    except ImportError as exc:
        raise VisionOCRError("Local OCR engine is unavailable; install pytesseract and Tesseract.") from exc
    except VisionOCRError:
        raise
    except Exception as exc:
        raise VisionOCRError(
            "Local OCR engine is unavailable or could not process this image. Check Tesseract and language data."
        ) from exc

    if not isinstance(recognized, str):
        raise VisionOCRError("OCR engine returned an invalid text result.")
    safe_text = "".join(
        char for char in recognized
        if char in "\n\t" or ord(char) >= 32
    ).strip()
    truncated = len(safe_text) > MAX_OCR_TEXT_CHARS
    return {
        "text": safe_text[:MAX_OCR_TEXT_CHARS],
        "language": language,
        "truncated": truncated,
    }
