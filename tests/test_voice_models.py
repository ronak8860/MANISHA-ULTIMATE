import io
import zipfile

import pytest

from manisha.core.voice_models import (
    MODEL_CATALOG,
    download_and_install_model,
    is_valid_model,
)


def _model_archive(model_id):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name in (
            "am/final.mdl",
            "conf/mfcc.conf",
            "conf/model.conf",
            "graph/phones.txt",
            "graph/words.txt",
        ):
            archive.writestr(f"{model_id}/{name}", "fixture")
    return stream.getvalue()


class _Response(io.BytesIO):
    def __init__(self, content):
        super().__init__(content)
        self.headers = {"Content-Length": str(len(content))}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_catalog_contains_official_small_hindi_and_english_models():
    assert MODEL_CATALOG["hindi"]["size_mb"] == 42
    assert MODEL_CATALOG["english"]["size_mb"] == 40
    assert "alphacephei.com/vosk/models/" in MODEL_CATALOG["hindi"]["url"]
    assert "alphacephei.com/vosk/models/" in MODEL_CATALOG["english"]["url"]


def test_installs_model_and_reports_progress(tmp_path, monkeypatch):
    model_id = MODEL_CATALOG["hindi"]["model_id"]
    payload = _model_archive(model_id)
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout=30: _Response(payload),
    )
    progress = []
    installed = download_and_install_model(
        "hindi", tmp_path, progress=lambda received, total: progress.append((received, total))
    )
    assert installed == tmp_path / model_id
    assert is_valid_model(installed)
    assert progress[-1] == (len(payload), len(payload))


def test_rejects_archive_path_traversal(tmp_path, monkeypatch):
    stream = io.BytesIO()
    model_id = MODEL_CATALOG["hindi"]["model_id"]
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(f"{model_id}/am/final.mdl", "ok")
        archive.writestr(f"{model_id}/../../outside.txt", "bad")
    payload = stream.getvalue()
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout=30: _Response(payload),
    )
    with pytest.raises(ValueError, match="unsafe"):
        download_and_install_model("hindi", tmp_path)
    assert not (tmp_path.parent / "outside.txt").exists()


def test_rejects_unknown_language(tmp_path):
    with pytest.raises(ValueError, match="Unsupported"):
        download_and_install_model("klingon", tmp_path)


def test_existing_valid_model_skips_network(tmp_path, monkeypatch):
    model_id = MODEL_CATALOG["english"]["model_id"]
    model_dir = tmp_path / model_id
    for relative in ("am/final.mdl", "conf/mfcc.conf", "conf/model.conf", "graph/phones.txt", "graph/words.txt"):
        target = model_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture", encoding="utf-8")
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *args, **kwargs: pytest.fail("network should not be used"),
    )
    assert download_and_install_model("english", tmp_path) == model_dir


def test_invalid_existing_model_directory_is_preserved_and_not_replaced(tmp_path, monkeypatch):
    model_id = MODEL_CATALOG["hindi"]["model_id"]
    target = tmp_path / model_id
    target.mkdir()
    marker = target / "user-data.txt"
    marker.write_text("preserve", encoding="utf-8")
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *args, **kwargs: pytest.fail("must not download over an existing directory"),
    )
    with pytest.raises(FileExistsError, match="already exists"):
        download_and_install_model("hindi", tmp_path)
    assert marker.read_text(encoding="utf-8") == "preserve"


def test_rejects_duplicate_archive_members(tmp_path, monkeypatch):
    model_id = MODEL_CATALOG["hindi"]["model_id"]
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(f"{model_id}/am/final.mdl", "first")
        archive.writestr(f"{model_id}/am/final.mdl", "second")
    payload = stream.getvalue()
    monkeypatch.setattr(
        "urllib.request.urlopen", lambda request, timeout=30: _Response(payload)
    )
    with pytest.raises(ValueError, match="duplicate"):
        download_and_install_model("hindi", tmp_path)


def test_rejects_special_file_archive_members(tmp_path, monkeypatch):
    import stat

    model_id = MODEL_CATALOG["hindi"]["model_id"]
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        info = zipfile.ZipInfo(f"{model_id}/am/final.mdl")
        info.external_attr = (stat.S_IFIFO | 0o600) << 16
        archive.writestr(info, "not a regular file")
    payload = stream.getvalue()
    monkeypatch.setattr(
        "urllib.request.urlopen", lambda request, timeout=30: _Response(payload)
    )
    with pytest.raises(ValueError, match="special file"):
        download_and_install_model("hindi", tmp_path)


def test_rejects_redirect_outside_official_model_host(tmp_path, monkeypatch):
    model_id = MODEL_CATALOG["hindi"]["model_id"]
    payload = _model_archive(model_id)

    class RedirectedResponse(_Response):
        def geturl(self):
            return "https://attacker.example/model.zip"

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda request, timeout=30: RedirectedResponse(payload),
    )
    with pytest.raises(ValueError, match="redirect"):
        download_and_install_model("hindi", tmp_path)


def test_rejects_encrypted_archive_members(tmp_path, monkeypatch):
    model_id = MODEL_CATALOG["hindi"]["model_id"]
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(f"{model_id}/am/final.mdl", "fixture")
    payload = bytearray(stream.getvalue())
    # Set the encrypted bit in both local and central directory headers.
    local = payload.find(bytes.fromhex("504b0304"))
    central = payload.find(bytes.fromhex("504b0102"))
    assert local >= 0 and central >= 0
    payload[local + 6] |= 0x1
    payload[central + 8] |= 0x1
    monkeypatch.setattr(
        "urllib.request.urlopen", lambda request, timeout=30: _Response(payload)
    )
    with pytest.raises(ValueError, match="(?i)encrypted"):
        download_and_install_model("hindi", tmp_path)


def test_rejects_extreme_compression_ratio(tmp_path, monkeypatch):
    model_id = MODEL_CATALOG["hindi"]["model_id"]
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{model_id}/am/final.mdl", b"A" * (2 * 1024 * 1024))
    payload = stream.getvalue()
    monkeypatch.setattr(
        "urllib.request.urlopen", lambda request, timeout=30: _Response(payload)
    )
    with pytest.raises(ValueError, match="compression ratio"):
        download_and_install_model("hindi", tmp_path)
