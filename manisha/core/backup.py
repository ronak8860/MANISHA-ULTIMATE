"""Safe, verified backup creation for MANISHA's local SQLite database."""
import os
import sqlite3
import tempfile
from pathlib import Path


def create_database_backup(source_path, destination_path):
    """Create a consistent SQLite backup without modifying or overwriting either file."""
    source = Path(source_path).expanduser().resolve()
    destination = Path(destination_path).expanduser().resolve()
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
