"""Bounded local file helpers with no delete or overwrite operation."""
from pathlib import Path
import re
import shutil

SENSITIVE_FILE_NAMES = {
    ".env", ".env.local", ".env.production", "credentials",
    "credentials.json", "secrets", "secrets.json", "id_rsa", "id_ed25519",
}
SENSITIVE_SUFFIXES = {".pem", ".p12", ".pfx", ".key", ".keystore"}
MAX_COPY_BYTES = 50_000_000


def _is_sensitive_file(path):
    name = path.name.casefold()
    return (
        name in SENSITIVE_FILE_NAMES or name.startswith(".env.")
        or "credential" in name or "secret" in name
        or path.suffix.casefold() in SENSITIVE_SUFFIXES
    )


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
        if _is_sensitive_file(source):
            raise PermissionError("Credential and private-key files cannot be read by MANISHA.")
        if source.stat().st_size > max_bytes:
            raise ValueError(f"File exceeds the {max_bytes}-byte size limit.")
        try:
            # Read at most one byte beyond the configured limit so a file that
            # grows after stat() cannot cause an unbounded allocation.
            with source.open("rb") as stream:
                raw = stream.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise ValueError(f"File exceeds the {max_bytes}-byte size limit.")
            content = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("File is not valid UTF-8 text.") from exc

        # Redact common secret assignments and bearer/API token formats before
        # returning any file content to the model or chat history.
        content = re.sub(
            r"(?im)(\b(?:api[_ -]?key|password|passwd|secret|token|client[_ -]?secret)\b\s*[:=]\s*).*$",
            r"\1[REDACTED]",
            content,
        )
        content = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*", "Bearer [REDACTED]", content)
        content = re.sub(r"\b(?:sk-[A-Za-z0-9_-]{16,}|gsk_[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})\b", "[REDACTED]", content)
        content = re.sub(r"(?i)\bOTP\s+(?:is\s+)?[:=]?\s*\d{4,8}\b", "OTP [REDACTED]", content)
        return content

    @staticmethod
    def copy_file(source, destination, max_bytes=MAX_COPY_BYTES):
        source_path = Path(source)
        destination_path = Path(destination)
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 1 <= max_bytes <= MAX_COPY_BYTES:
            raise ValueError(f"Copy size limit must be between 1 and {MAX_COPY_BYTES} bytes.")
        if source_path.is_symlink() or not source_path.is_file():
            raise ValueError("Source must be an existing regular file.")
        if _is_sensitive_file(source_path):
            raise PermissionError("Credential and private-key files cannot be copied by MANISHA.")
        if source_path.stat().st_size > max_bytes:
            raise ValueError(f"Source exceeds the {max_bytes}-byte copy size limit.")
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
            copied = 0
            with source_path.open("rb") as source_stream:
                with destination_path.open("xb") as target_stream:
                    created_destination = True
                    while True:
                        chunk = source_stream.read(min(1024 * 1024, max_bytes - copied + 1))
                        if not chunk:
                            break
                        copied += len(chunk)
                        if copied > max_bytes:
                            raise ValueError(f"Source exceeds the {max_bytes}-byte copy size limit.")
                        target_stream.write(chunk)
                    target_stream.flush()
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
