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
