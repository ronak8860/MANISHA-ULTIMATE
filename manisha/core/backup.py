"""Safe, verified backup creation for MANISHA's local SQLite database."""
import os
import sqlite3
import tempfile
from pathlib import Path


def create_database_backup(source_path, destination_path):
    """Create a consistent SQLite backup without modifying or overwriting either file."""
    source_input = Path(source_path).expanduser()
    destination_input = Path(destination_path).expanduser()
    if source_input.is_symlink():
        raise ValueError("Database source cannot be a symbolic link.")
    if destination_input.is_symlink():
        raise ValueError("Backup destination cannot be a symbolic link.")
    source = source_input.resolve()
    destination = destination_input.resolve()
    if not source.is_file():
        raise ValueError("The MANISHA database does not exist.")
    if source == destination:
        raise ValueError("Backup destination must be different from the live database.")
    if not destination.parent.is_dir():
        raise ValueError("Choose an existing folder for the backup.")
    if destination.exists():
        raise FileExistsError("That backup file already exists. Choose a new filename.")

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=str(destination.parent)
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with sqlite3.connect(str(source), timeout=10) as original:
            with sqlite3.connect(str(temporary), timeout=10) as backup:
                original.backup(backup)
                result = backup.execute("PRAGMA integrity_check").fetchone()
                if not result or result[0] != "ok":
                    raise RuntimeError("SQLite integrity check failed; backup was not saved.")
        # A hard link publishes the verified file atomically and fails if the
        # destination appeared after the initial existence check.
        os.link(str(temporary), str(destination))
        size = destination.stat().st_size
        return {"path": str(destination), "size_bytes": size, "integrity": "ok"}
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass



def restore_database_backup(backup_path, destination_path):
    """Restore a verified backup to a NEW file; never replace the live database."""
    backup_input = Path(backup_path).expanduser()
    destination_input = Path(destination_path).expanduser()
    if backup_input.is_symlink():
        raise ValueError("Backup source cannot be a symbolic link.")
    if destination_input.is_symlink():
        raise ValueError("Recovery destination cannot be a symbolic link.")
    backup = backup_input.resolve()
    destination = destination_input.resolve()
    verify_database_integrity(backup)
    if backup == destination:
        raise ValueError("Recovery destination must be different from the selected backup.")
    if not destination.parent.is_dir():
        raise ValueError("Choose an existing folder for the recovered database.")
    if destination.exists():
        raise FileExistsError("Recovery destination already exists; no file was changed.")
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".restore.tmp", dir=str(destination.parent)
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with backup.open("rb") as source, temporary.open("wb") as output:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        verify_database_integrity(temporary)
        os.link(str(temporary), str(destination))
        return {
            "path": str(destination),
            "size_bytes": destination.stat().st_size,
            "integrity": "ok",
            "restored_to_new_file": True,
        }
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def verify_database_integrity(database_path):
    """Check a SQLite database read-only and report its path, size and integrity."""
    database_input = Path(database_path).expanduser()
    if database_input.is_symlink():
        raise ValueError("Database cannot be a symbolic link.")
    database = database_input.resolve()
    if not database.is_file():
        raise ValueError("The selected database does not exist.")

    try:
        # mode=ro ensures verification cannot create a file or alter its contents.
        with sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=5) as connection:
            result = connection.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.DatabaseError as exc:
        raise ValueError("The selected file is not a valid SQLite database.") from exc

    if not result or result[0] != "ok":
        raise RuntimeError("SQLite integrity check failed.")
    return {
        "path": str(database),
        "size_bytes": database.stat().st_size,
        "integrity": "ok",
    }
