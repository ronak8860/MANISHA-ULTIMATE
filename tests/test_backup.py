import sqlite3

import pytest

from manisha.core.backup import (
    create_database_backup,
    verify_database_integrity,
    restore_database_backup,
)


def test_backup_is_a_consistent_copy_and_leaves_source_unchanged(tmp_path):
    source = tmp_path / "manisha.sqlite3"
    destination = tmp_path / "backup.sqlite3"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT)")
        db.execute("INSERT INTO notes(text) VALUES ('keep this note')")

    result = create_database_backup(source, destination)

    assert result["integrity"] == "ok"
    assert result["size_bytes"] > 0
    with sqlite3.connect(destination) as db:
        assert db.execute("SELECT text FROM notes").fetchone()[0] == "keep this note"
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    with sqlite3.connect(source) as db:
        assert db.execute("SELECT text FROM notes").fetchone()[0] == "keep this note"


def test_backup_refuses_to_overwrite_existing_destination(tmp_path):
    source = tmp_path / "live.sqlite3"
    destination = tmp_path / "backup.sqlite3"
    sqlite3.connect(source).close()
    destination.write_bytes(b"existing backup")

    with pytest.raises(FileExistsError):
        create_database_backup(source, destination)

    assert destination.read_bytes() == b"existing backup"


def test_backup_rejects_missing_source_and_same_path(tmp_path):
    missing = tmp_path / "missing.sqlite3"
    with pytest.raises(ValueError):
        create_database_backup(missing, tmp_path / "backup.sqlite3")

    source = tmp_path / "live.sqlite3"
    sqlite3.connect(source).close()
    with pytest.raises(ValueError):
        create_database_backup(source, source)


def test_backup_requires_existing_destination_folder(tmp_path):
    source = tmp_path / "live.sqlite3"
    sqlite3.connect(source).close()

    with pytest.raises(ValueError):
        create_database_backup(source, tmp_path / "not-created" / "backup.sqlite3")


def test_database_verification_checks_integrity_without_modifying_file(tmp_path):
    database = tmp_path / "backup.sqlite3"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE notes (text TEXT)")
        db.execute("INSERT INTO notes VALUES ('preserve me')")
    original_bytes = database.read_bytes()

    result = verify_database_integrity(database)

    assert result == {
        "path": str(database.resolve()),
        "size_bytes": len(original_bytes),
        "integrity": "ok",
    }
    assert database.read_bytes() == original_bytes


def test_database_verification_rejects_missing_and_non_sqlite_files(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        verify_database_integrity(tmp_path / "missing.sqlite3")

    invalid = tmp_path / "not-a-database.sqlite3"
    invalid.write_bytes(b"not a sqlite database")
    with pytest.raises(ValueError, match="valid SQLite"):
        verify_database_integrity(invalid)


def test_restore_creates_verified_recovery_copy_without_overwriting(tmp_path):
    source = tmp_path / "live.sqlite3"
    backup = tmp_path / "backup.sqlite3"
    restored = tmp_path / "recovered.sqlite3"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE notes (text TEXT)")
        db.execute("INSERT INTO notes VALUES ('restore me')")
    create_database_backup(source, backup)
    result = restore_database_backup(backup, restored)
    assert result["integrity"] == "ok"
    assert result["restored_to_new_file"] is True
    with sqlite3.connect(restored) as db:
        assert db.execute("SELECT text FROM notes").fetchone()[0] == "restore me"
    with sqlite3.connect(source) as db:
        assert db.execute("SELECT text FROM notes").fetchone()[0] == "restore me"


def test_restore_refuses_to_overwrite_existing_destination(tmp_path):
    backup = tmp_path / "backup.sqlite3"
    destination = tmp_path / "recovered.sqlite3"
    sqlite3.connect(backup).close()
    destination.write_bytes(b"keep existing file")
    with pytest.raises(FileExistsError):
        restore_database_backup(backup, destination)
    assert destination.read_bytes() == b"keep existing file"


def test_restore_rejects_invalid_backup_and_missing_folder(tmp_path):
    invalid = tmp_path / "invalid.sqlite3"
    invalid.write_bytes(b"not sqlite")
    with pytest.raises(ValueError, match="valid SQLite"):
        restore_database_backup(invalid, tmp_path / "restored.sqlite3")
    backup = tmp_path / "valid.sqlite3"
    sqlite3.connect(backup).close()
    with pytest.raises(ValueError, match="existing folder"):
        restore_database_backup(backup, tmp_path / "missing" / "restored.sqlite3")

def test_backup_rejects_symlinked_database_source(tmp_path):
    real = tmp_path / "real.sqlite3"
    sqlite3.connect(real).close()
    link = tmp_path / "linked.sqlite3"
    try:
        link.symlink_to(real)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not available in this environment.")
    with pytest.raises(ValueError, match="symbolic link"):
        create_database_backup(link, tmp_path / "backup.sqlite3")


def test_restore_rejects_symlinked_backup_source(tmp_path):
    real = tmp_path / "real.sqlite3"
    sqlite3.connect(real).close()
    link = tmp_path / "linked.sqlite3"
    try:
        link.symlink_to(real)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not available in this environment.")
    with pytest.raises(ValueError, match="symbolic link"):
        restore_database_backup(link, tmp_path / "restored.sqlite3")
