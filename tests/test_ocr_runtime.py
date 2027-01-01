from types import SimpleNamespace

from manisha.core.ocr_runtime import configure_bundled_tesseract


def test_bundled_tesseract_is_configured_when_engine_and_language_data_exist(tmp_path, monkeypatch):
    root = tmp_path / "tesseract"
    tessdata = root / "tessdata"
    tessdata.mkdir(parents=True)
    executable = root / "tesseract.exe"
    executable.write_bytes(b"test")
    (tessdata / "eng.traineddata").write_bytes(b"eng")
    module = SimpleNamespace(pytesseract=SimpleNamespace(tesseract_cmd="system"))
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)

    result = configure_bundled_tesseract(module, bundle_root=root)

    assert result["available"] is True
    assert result["source"] == "bundled"
    assert module.pytesseract.tesseract_cmd == str(executable)
    assert __import__("os").environ["TESSDATA_PREFIX"] == str(tessdata)


def test_missing_bundle_preserves_system_tesseract_configuration(tmp_path):
    module = SimpleNamespace(pytesseract=SimpleNamespace(tesseract_cmd="existing"))
    result = configure_bundled_tesseract(module, bundle_root=tmp_path)
    assert result == {"available": False, "source": "system"}
    assert module.pytesseract.tesseract_cmd == "existing"
