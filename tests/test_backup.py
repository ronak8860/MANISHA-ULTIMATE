import sqlite3

import pytest

from manisha.core.backup import create_database_backup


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
