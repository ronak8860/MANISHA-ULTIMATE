"""Locate a bundled Tesseract runtime without changing user-installed settings."""
from __future__ import annotations

import os
from pathlib import Path
import sys


def configure_bundled_tesseract(pytesseract_module, *, bundle_root=None):
    """Point pytesseract at packaged Tesseract when present; otherwise leave PATH alone."""
    if bundle_root is None:
        extraction = getattr(sys, "_MEIPASS", None)
        if extraction:
            bundle_root = Path(extraction) / "tesseract"
        elif getattr(sys, "frozen", False):
            bundle_root = Path(sys.executable).resolve().parent / "tesseract"
        else:
            return {"available": False, "source": "system"}
    root = Path(bundle_root)
    executable = root / "tesseract.exe"
    tessdata = root / "tessdata"
    if not executable.is_file() or not tessdata.is_dir():
        return {"available": False, "source": "system"}
    try:
        engine = getattr(pytesseract_module, "pytesseract", pytesseract_module)
        engine.tesseract_cmd = str(executable)
        os.environ["TESSDATA_PREFIX"] = str(tessdata)
        return {"available": True, "source": "bundled",
                "executable": str(executable), "tessdata": str(tessdata)}
    except (AttributeError, OSError, TypeError):
        return {"available": False, "source": "system"}
