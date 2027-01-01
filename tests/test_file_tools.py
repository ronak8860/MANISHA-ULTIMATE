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
    from types import SimpleNamespace

    path = tmp_path / "growing.txt"
    path.write_text("larger than limit", encoding="utf-8")
    original_stat = Path.stat

    def stale_stat(self, *args, **kwargs):
        result = original_stat(self, *args, **kwargs)
        if self == path:
            return SimpleNamespace(st_size=1, st_mode=result.st_mode)
        return result

    monkeypatch.setattr(Path, "stat", stale_stat)
    # The bounded read must still stop at max_bytes + 1, regardless of stat().
    with pytest.raises(ValueError, match="size limit"):
        FileTools.read_text_file(path, max_bytes=3)


def test_quarantine_file_is_recoverable_and_restore_returns_it_to_original_path(tmp_path):
    source = tmp_path / "report.txt"
    source.write_text("important report", encoding="utf-8")
    recovery = tmp_path / "recovery"

    item = FileTools.quarantine_file(source, recovery)
    assert not source.exists()
    assert item["token"]
    assert Path(item["quarantine_path"]).exists()

    restored = FileTools.restore_file(item["token"], recovery)
    assert restored == str(source)
    assert source.read_text(encoding="utf-8") == "important report"
    assert not Path(item["quarantine_path"]).exists()


def test_restore_refuses_to_overwrite_an_existing_original_file(tmp_path):
    source = tmp_path / "report.txt"
    source.write_text("old", encoding="utf-8")
    recovery = tmp_path / "recovery"
    item = FileTools.quarantine_file(source, recovery)
    source.write_text("new", encoding="utf-8")

    with pytest.raises(FileExistsError):
        FileTools.restore_file(item["token"], recovery)
    assert source.read_text(encoding="utf-8") == "new"
    assert Path(item["quarantine_path"]).exists()


@pytest.mark.parametrize("filename", [".env", "credentials.json", "private.key"])
def test_quarantine_refuses_credential_files(tmp_path, filename):
    source = tmp_path / filename
    source.write_text("secret", encoding="utf-8")
    with pytest.raises(PermissionError, match="credential"):
        FileTools.quarantine_file(source, tmp_path / "recovery")
    assert source.exists()


def test_quarantine_refuses_symlink_files(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("safe", encoding="utf-8")
    link = tmp_path / "link.txt"
    try:
        link.symlink_to(source)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks are unavailable in this environment")
    with pytest.raises(ValueError, match="symbolic link"):
        FileTools.quarantine_file(link, tmp_path / "recovery")
    assert source.exists()



def test_list_recovery_returns_only_metadata_for_valid_recovery_entries(tmp_path):
    source = tmp_path / "report.txt"
    source.write_text("private report contents", encoding="utf-8")
    recovery = tmp_path / "recovery"
    item = FileTools.quarantine_file(source, recovery)

    listed = FileTools.list_recovery(recovery)
    assert len(listed) == 1
    assert listed[0]["token"] == item["token"]
    assert listed[0]["original_name"] == "report.txt"
    assert "private report contents" not in str(listed)


def test_restore_rejects_invalid_token_and_tampered_manifest(tmp_path):
    recovery = tmp_path / "recovery"
    with pytest.raises(ValueError, match="token"):
        FileTools.restore_file("../outside", recovery)

    source = tmp_path / "report.txt"
    source.write_text("data", encoding="utf-8")
    item = FileTools.quarantine_file(source, recovery)
    manifest = recovery / f"{item['token']}.json"
    manifest.write_text('{"token":"wrong","original_path":"/tmp/x","original_name":"x","stored_name":"wrong.data"}', encoding="utf-8")
    with pytest.raises(ValueError, match="metadata"):
        FileTools.restore_file(item["token"], recovery)


def _make_directory_symlink(link, target):
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlinks are unavailable in this environment")


def test_read_text_file_rejects_symlinked_parent_directory(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "notes.txt").write_text("private", encoding="utf-8")
    linked = tmp_path / "linked"
    _make_directory_symlink(linked, real)

    with pytest.raises(ValueError, match="symbolic link"):
        FileTools.read_text_file(linked / "notes.txt")


def test_copy_file_rejects_symlinked_destination_parent(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("safe", encoding="utf-8")
    real = tmp_path / "real"
    real.mkdir()
    linked = tmp_path / "linked"
    _make_directory_symlink(linked, real)

    with pytest.raises(ValueError, match="symbolic link"):
        FileTools.copy_file(source, linked / "copy.txt")
    assert not (real / "copy.txt").exists()


def test_quarantine_file_rejects_symlinked_source_parent(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    source = real / "report.txt"
    source.write_text("safe", encoding="utf-8")
    linked = tmp_path / "linked"
    _make_directory_symlink(linked, real)

    with pytest.raises(ValueError, match="symbolic link"):
        FileTools.quarantine_file(linked / "report.txt", tmp_path / "recovery")
    assert source.exists()


def test_list_recovery_rejects_symlinked_recovery_parent(tmp_path):
    real = tmp_path / "real-recovery"
    real.mkdir()
    linked = tmp_path / "linked-recovery"
    _make_directory_symlink(linked, real)

    with pytest.raises(ValueError, match="symbolic link"):
        FileTools.list_recovery(linked)


def test_restore_rejects_symlinked_original_parent_from_manifest(tmp_path):
    source = tmp_path / "report.txt"
    source.write_text("safe", encoding="utf-8")
    recovery = tmp_path / "recovery"
    item = FileTools.quarantine_file(source, recovery)

    real = tmp_path / "real"
    real.mkdir()
    linked = tmp_path / "linked"
    _make_directory_symlink(linked, real)
    manifest = recovery / f"{item['token']}.json"
    record = __import__("json").loads(manifest.read_text(encoding="utf-8"))
    record["original_path"] = str(linked / "report.txt")
    manifest.write_text(__import__("json").dumps(record), encoding="utf-8")

    with pytest.raises(ValueError, match="symbolic link"):
        FileTools.restore_file(item["token"], recovery)
    assert Path(item["quarantine_path"]).exists()


def test_write_text_file_creates_utf8_file_without_overwriting(tmp_path):
    destination = tmp_path / "notes.txt"
    result = FileTools.write_text_file(destination, "नमस्ते MANISHA")
    assert destination.read_text(encoding="utf-8") == "नमस्ते MANISHA"
    assert result["size_bytes"] == len("नमस्ते MANISHA".encode("utf-8"))
    with pytest.raises(FileExistsError):
        FileTools.write_text_file(destination, "replacement")
    assert destination.read_text(encoding="utf-8") == "नमस्ते MANISHA"

@pytest.mark.parametrize("filename", [".env", "credentials.json", "secrets.txt", "private.key"])
def test_write_text_file_refuses_sensitive_destinations(tmp_path, filename):
    destination = tmp_path / filename
    with pytest.raises(PermissionError, match="Credential"):
        FileTools.write_text_file(destination, "must not be written")
    assert not destination.exists()

def test_write_text_file_enforces_byte_limit_and_rejects_nul(tmp_path):
    with pytest.raises(ValueError, match="size limit"):
        FileTools.write_text_file(tmp_path / "large.txt", "नमस्ते", max_bytes=5)
    with pytest.raises(ValueError, match="NUL"):
        FileTools.write_text_file(tmp_path / "nul.txt", "bad\x00text")
    assert not (tmp_path / "large.txt").exists()
    assert not (tmp_path / "nul.txt").exists()

def test_write_text_file_rejects_symlinked_parent(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    linked = tmp_path / "linked"
    _make_directory_symlink(linked, real)
    with pytest.raises(ValueError, match="symbolic link"):
        FileTools.write_text_file(linked / "notes.txt", "unsafe")
    assert not (real / "notes.txt").exists()

def test_create_directory_creates_one_level_only(tmp_path):
    destination = tmp_path / "new-folder"
    assert FileTools.create_directory(destination) == {"path": str(destination), "created": True}
    assert destination.is_dir()
    with pytest.raises(FileExistsError):
        FileTools.create_directory(destination)

def test_create_directory_rejects_missing_parent_and_symlinked_parent(tmp_path):
    with pytest.raises(ValueError, match="Parent folder"):
        FileTools.create_directory(tmp_path / "missing" / "child")
    real = tmp_path / "real"
    real.mkdir()
    linked = tmp_path / "linked"
    _make_directory_symlink(linked, real)
    with pytest.raises(ValueError, match="symbolic link"):
        FileTools.create_directory(linked / "child")
    assert not (real / "child").exists()


@pytest.mark.parametrize("secret", [
    "AKIAIOSFODNN7EXAMPLE",
    "AIza" + "A" * 35,
    "sk_live_1234567890abcdefghijklmnop",
    "rk_test_1234567890abcdefghijklmnop",
    "-----BEGIN RSA PRIVATE KEY-----\\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASC\\n-----END RSA PRIVATE KEY-----",
])
def test_read_text_file_redacts_additional_provider_credentials(tmp_path, secret):
    path = tmp_path / "provider-notes.txt"
    path.write_text("Reference: " + secret, encoding="utf-8")

    result = FileTools.read_text_file(path)

    assert secret not in result
    assert "[REDACTED]" in result


def test_restore_preserves_restored_data_if_manifest_cleanup_fails(tmp_path, monkeypatch):
    source = tmp_path / "report.txt"
    source.write_text("important restored data", encoding="utf-8")
    recovery = tmp_path / "recovery"
    item = FileTools.quarantine_file(source, recovery)

    original_unlink = Path.unlink
    manifest = recovery / f"{item['token']}.json"

    def fail_manifest_cleanup(path, *args, **kwargs):
        if path == manifest:
            raise OSError("simulated manifest cleanup failure")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_manifest_cleanup)

    with pytest.raises(OSError, match="manifest cleanup"):
        FileTools.restore_file(item["token"], recovery)

    assert source.read_text(encoding="utf-8") == "important restored data"
    assert not Path(item["quarantine_path"]).exists()
