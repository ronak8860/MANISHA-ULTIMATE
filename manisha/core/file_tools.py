"""Bounded local file helpers with no delete or overwrite operation."""
from pathlib import Path
import shutil


class FileTools:
    """Small, explicit-path file operations intended for permission-gated tools."""

    @staticmethod
    def list_directory(path, max_entries=200):
        if isinstance(max_entries, bool) or not isinstance(max_entries, int) or not 1 <= max_entries <= 500:
            raise ValueError("Directory listing limit must be between 1 and 500.")
        directory = Path(path)
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("Path must be an existing directory, not a symbolic link.")
        entries = []
        for item in sorted(directory.iterdir(), key=lambda entry: entry.name.casefold())[:max_entries]:
            if item.is_symlink():
                kind, size = "symlink", None
            elif item.is_dir():
                kind, size = "directory", None
            elif item.is_file():
                kind, size = "file", item.stat().st_size
            else:
                kind, size = "other", None
            entries.append({"name": item.name, "kind": kind, "size_bytes": size})
        return entries

    @staticmethod
    def read_text_file(path, max_bytes=1_000_000):
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 1 <= max_bytes <= 5_000_000:
            raise ValueError("Text file size limit must be between 1 and 5,000,000 bytes.")
        source = Path(path)
        if source.is_symlink() or not source.is_file():
            raise ValueError("Path must be an existing regular file, not a symbolic link.")
        if source.stat().st_size > max_bytes:
            raise ValueError(f"File exceeds the {max_bytes}-byte size limit.")
        try:
            return source.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("File is not valid UTF-8 text.") from exc

    @staticmethod
    def copy_file(source, destination):
        source_path = Path(source)
        destination_path = Path(destination)
        if source_path.is_symlink() or not source_path.is_file():
            raise ValueError("Source must be an existing regular file.")
        if destination_path.name in {"", ".", ".."}:
            raise ValueError("Destination must name a new file.")
        if not destination_path.parent.is_dir() or destination_path.parent.is_symlink():
            raise ValueError("Destination folder must already exist and cannot be a symbolic link.")
        destination_path = destination_path.parent / destination_path.name
        if source_path.resolve() == destination_path.resolve():
            raise ValueError("Source and destination must be different files.")
        if destination_path.is_symlink():
            raise ValueError("Destination cannot be a symbolic link.")
        # Exclusive creation prevents accidental overwrite and handles races.
        created_destination = False
        try:
            with source_path.open("rb") as source_stream:
                with destination_path.open("xb") as target_stream:
                    created_destination = True
                    shutil.copyfileobj(source_stream, target_stream)
            shutil.copystat(source_path, destination_path, follow_symlinks=False)
        except Exception:
            # Never remove a pre-existing destination when exclusive creation fails.
            if created_destination:
                try:
                    destination_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        return str(destination_path)
