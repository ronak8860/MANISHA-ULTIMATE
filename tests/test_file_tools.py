from pathlib import Path

import pytest

from manisha.core.file_tools import FileTools


def test_list_directory_returns_bounded_entries(tmp_path):
    (tmp_path / "report.txt").write_text("hello", encoding="utf-8")
    (tmp_path / "subfolder").mkdir()
    result = FileTools.list_directory(tmp_path)
    assert {item["name"] for item in result} == {"report.txt", "subfolder"}
    assert next(item for item in result if item["name"] == "report.txt")["kind"] == "file"


def test_read_text_file_reads_utf8_with_a_size_limit(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("Dispatch ready", encoding="utf-8")
    assert FileTools.read_text_file(path) == "Dispatch ready"


def test_read_text_file_rejects_large_and_binary_files(tmp_path):
    large = tmp_path / "large.txt"
    large.write_text("x" * 100, encoding="utf-8")
    with pytest.raises(ValueError, match="size limit"):
        FileTools.read_text_file(large, max_bytes=10)

    binary = tmp_path / "binary.bin"
    binary.write_bytes(b"\xff\xfe")
    with pytest.raises(ValueError, match="UTF-8"):
        FileTools.read_text_file(binary)


def test_copy_file_creates_new_copy_without_overwriting_destination(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("original", encoding="utf-8")
    destination = tmp_path / "copy.txt"
    assert FileTools.copy_file(source, destination) == str(destination)
    assert destination.read_text(encoding="utf-8") == "original"

    with pytest.raises(FileExistsError):
        FileTools.copy_file(source, destination)
    assert destination.read_text(encoding="utf-8") == "original"


def test_copy_file_rejects_same_file_and_directories(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("data", encoding="utf-8")
    with pytest.raises(ValueError, match="different"):
        FileTools.copy_file(source, source)
    with pytest.raises(ValueError, match="regular file"):
        FileTools.copy_file(tmp_path, tmp_path / "copy")


def test_read_text_file_redacts_inline_credentials_and_bearer_tokens(tmp_path):
    path = tmp_path / "settings.txt"
    path.write_text(
        "API_KEY=sk-abcdefghijklmnopqrstuvwxyz123456\n"
        "password: \"my secret value\"\n"
        "Authorization: Bearer abcdefghijklmnopqrstuvwxyz123456\n"
        "safe=value\n",
        encoding="utf-8",
    )
    result = FileTools.read_text_file(path)
    assert "abcdefghijklmnopqrstuvwxyz123456" not in result
    assert "my secret value" not in result
    assert "Bearer abcdefghijklmnopqrstuvwxyz123456" not in result
    assert "safe=value" in result


@pytest.mark.parametrize("filename", [
    ".env", ".env.local", "credentials.json", "secrets.txt",
    "id_rsa", "private.key", "certificate.pem",
])
def test_read_text_file_refuses_credential_files(tmp_path, filename):
    path = tmp_path / filename
    path.write_text("sensitive material", encoding="utf-8")
    with pytest.raises(PermissionError, match="(?i)credential"):
        FileTools.read_text_file(path)


@pytest.mark.parametrize("filename", [
    ".env", ".env.local", "credentials.json", "secrets.txt",
    "id_rsa", "private.key", "certificate.pem",
])
def test_copy_file_refuses_credential_and_private_key_files(tmp_path, filename):
    source = tmp_path / filename
    source.write_text("sensitive material", encoding="utf-8")
    with pytest.raises(PermissionError, match="(?i)credential"):
        FileTools.copy_file(source, tmp_path / "copy.txt")
    assert not (tmp_path / "copy.txt").exists()


def test_copy_file_enforces_a_hard_size_limit_and_cleans_partial_output(tmp_path):
    source = tmp_path / "large.txt"
    source.write_bytes(b"0123456789")
    destination = tmp_path / "copy.txt"
    with pytest.raises(ValueError, match="size limit"):
        FileTools.copy_file(source, destination, max_bytes=5)
    assert not destination.exists()


def test_read_text_file_does_not_trust_a_stale_size_check(tmp_path, monkeypatch):
    path = tmp_path / "growing.txt"
    path.write_text("small", encoding="utf-8")
    original_open = Path.open

    class GrowingReader:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.stream.close()
        def read(self, size=-1):
            return self.stream.read(size)

    def growing_open(self, *args, **kwargs):
        stream = original_open(self, *args, **kwargs)
        if self == path and args and args[0] == "rb":
            return GrowingReader(stream)
        return stream

    monkeypatch.setattr(Path, "open", growing_open)
    # The bounded read must still stop at max_bytes + 1, regardless of stat().
    with pytest.raises(ValueError, match="size limit"):
        FileTools.read_text_file(path, max_bytes=3)
