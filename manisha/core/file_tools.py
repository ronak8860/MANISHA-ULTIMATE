"""Bounded local file helpers with reversible quarantine and no overwrite operation."""
from pathlib import Path
import json
import os
import re
import shutil
import uuid

SENSITIVE_FILE_NAMES = {
    ".env", ".env.local", ".env.production", "credentials",
    "credentials.json", "secrets", "secrets.json", "id_rsa", "id_ed25519",
}
SENSITIVE_SUFFIXES = {".pem", ".p12", ".pfx", ".key", ".keystore"}
MAX_COPY_BYTES = 50_000_000


def _ensure_no_symlink_components(path):
    """Reject symlinks anywhere in a path, not only at its final component."""
    absolute = Path(os.path.abspath(os.fspath(path)))
    current = Path(absolute.anchor)
    for component in absolute.parts[1:]:
        current = current / component
        if current.is_symlink():
            raise ValueError("Path contains a symbolic link component.")
    return absolute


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
        _ensure_no_symlink_components(directory)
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
        _ensure_no_symlink_components(source)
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
        content = re.sub(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b", "[REDACTED]", content)
        content = re.sub(r"\bAIza[0-9A-Za-z_-]{35}\b", "[REDACTED]", content)
        content = re.sub(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b", "[REDACTED]", content)
        content = re.sub(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            "[REDACTED]",
            content,
            flags=re.DOTALL,
        )
        return content

    @staticmethod
    def copy_file(source, destination, max_bytes=MAX_COPY_BYTES):
        source_path = Path(source)
        destination_path = Path(destination)
        _ensure_no_symlink_components(source_path)
        _ensure_no_symlink_components(destination_path.parent)
        _ensure_no_symlink_components(destination_path)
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


    @staticmethod
    def write_text_file(path, content, max_bytes=1_000_000):
        """Create a new UTF-8 text file without overwriting existing data."""
        if not isinstance(content, str):
            raise TypeError("File content must be text.")
        if "\x00" in content:
            raise ValueError("Text content cannot contain NUL characters.")
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or not 1 <= max_bytes <= 5_000_000:
            raise ValueError("Text file size limit must be between 1 and 5,000,000 bytes.")
        destination = Path(path)
        _ensure_no_symlink_components(destination.parent)
        _ensure_no_symlink_components(destination)
        if destination.name in {"", ".", ".."} or destination.is_dir():
            raise ValueError("Destination must name a new regular file.")
        if _is_sensitive_file(destination):
            raise PermissionError("Credential and private-key files cannot be created by MANISHA.")
        if not destination.parent.is_dir():
            raise ValueError("Parent folder must already exist.")
        encoded = content.encode("utf-8", errors="strict")
        if len(encoded) > max_bytes:
            raise ValueError(f"Content exceeds the {max_bytes}-byte size limit.")
        created = False
        try:
            with destination.open("xb") as stream:
                created = True
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
        except Exception:
            if created:
                try:
                    destination.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        return {"path": str(destination), "size_bytes": len(encoded), "encoding": "utf-8"}

    @staticmethod
    def create_directory(path):
        """Create exactly one new directory under an existing non-symlink parent."""
        destination = Path(path)
        _ensure_no_symlink_components(destination.parent)
        _ensure_no_symlink_components(destination)
        if destination.name in {"", ".", ".."}:
            raise ValueError("Destination must name a new directory.")
        if not destination.parent.is_dir():
            raise ValueError("Parent folder must already exist.")
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("Destination already exists; MANISHA will not replace it.")
        destination.mkdir()
        return {"path": str(destination), "created": True}

    @staticmethod
    def quarantine_file(path, recovery_dir):
        """Move one regular non-secret file into a recoverable local vault."""
        source = Path(path)
        recovery = Path(recovery_dir)
        _ensure_no_symlink_components(source)
        _ensure_no_symlink_components(recovery)
        if source.is_symlink() or not source.is_file():
            raise ValueError("Path must be an existing regular file, not a symbolic link.")
        if _is_sensitive_file(source):
            raise PermissionError("credential and private-key files cannot be quarantined by MANISHA.")
        if source.stat().st_size > MAX_COPY_BYTES:
            raise ValueError(f"File exceeds the {MAX_COPY_BYTES}-byte recovery limit.")
        if recovery.is_symlink():
            raise ValueError("Recovery folder cannot be a symbolic link.")
        recovery.mkdir(parents=True, exist_ok=True)
        _ensure_no_symlink_components(recovery)
        if not recovery.is_dir():
            raise ValueError("Recovery path must be a directory.")
        source_resolved = source.resolve()
        recovery_resolved = recovery.resolve()
        if source_resolved == recovery_resolved or recovery_resolved in source_resolved.parents:
            raise ValueError("A file already inside the recovery folder cannot be quarantined again.")

        token = uuid.uuid4().hex
        stored = recovery / f"{token}.data"
        manifest = recovery / f"{token}.json"
        original = str(source_resolved)
        shutil.move(str(source), str(stored))
        try:
            with manifest.open("x", encoding="utf-8") as stream:
                json.dump({
                    "token": token,
                    "original_path": original,
                    "original_name": source.name,
                    "stored_name": stored.name,
                }, stream, ensure_ascii=False)
        except Exception:
            try:
                shutil.move(str(stored), str(source))
            finally:
                manifest.unlink(missing_ok=True)
            raise
        return {
            "token": token,
            "original_path": original,
            "quarantine_path": str(stored),
        }

    @staticmethod
    def list_recovery(recovery_dir, max_entries=200):
        """List recoverable file metadata without reading file contents."""
        if isinstance(max_entries, bool) or not isinstance(max_entries, int) or not 1 <= max_entries <= 500:
            raise ValueError("Recovery listing limit must be between 1 and 500.")
        recovery = Path(recovery_dir)
        _ensure_no_symlink_components(recovery)
        if recovery.is_symlink() or not recovery.is_dir():
            if not recovery.exists():
                return []
            raise ValueError("Recovery folder must be a directory, not a symbolic link.")
        entries = []
        for manifest in sorted(recovery.glob("*.json"), key=lambda item: item.name)[:max_entries]:
            if manifest.is_symlink() or not manifest.is_file():
                continue
            try:
                record = json.loads(manifest.read_text(encoding="utf-8"))
                token = record.get("token")
                stored = recovery / record.get("stored_name", "")
                if (not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token)
                        or stored.name != f"{token}.data" or stored.is_symlink() or not stored.is_file()):
                    continue
                entries.append({
                    "token": token,
                    "original_name": str(record.get("original_name", ""))[:255],
                    "original_path": str(record.get("original_path", ""))[:1024],
                    "size_bytes": stored.stat().st_size,
                })
            except (OSError, ValueError, TypeError):
                continue
        return entries

    @staticmethod
    def restore_file(token, recovery_dir):
        """Restore a quarantined file to its original path without overwriting."""
        if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
            raise ValueError("Recovery token is invalid.")
        recovery = Path(recovery_dir)
        _ensure_no_symlink_components(recovery)
        if recovery.is_symlink() or not recovery.is_dir():
            raise ValueError("Recovery folder is unavailable or unsafe.")
        manifest = recovery / f"{token}.json"
        stored = recovery / f"{token}.data"
        if manifest.is_symlink() or stored.is_symlink() or not manifest.is_file() or not stored.is_file():
            raise FileNotFoundError("Recovery item was not found.")
        record = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(record, dict):
            raise ValueError("Recovery metadata is invalid.")
        if (record.get("token") != token or record.get("stored_name") != stored.name
                or not isinstance(record.get("original_path"), str)):
            raise ValueError("Recovery metadata is invalid.")
        destination = Path(record["original_path"])
        _ensure_no_symlink_components(destination)
        if not destination.is_absolute() or destination.name != record.get("original_name"):
            raise ValueError("Original destination metadata is invalid.")
        if destination.parent.is_symlink() or not destination.parent.is_dir():
            raise ValueError("Original parent folder is unavailable or unsafe.")
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("Original destination already exists; MANISHA will not overwrite it.")
        if stored.stat().st_size > MAX_COPY_BYTES:
            raise ValueError(f"Recovery file exceeds the {MAX_COPY_BYTES}-byte restore limit.")
        created = False
        try:
            with stored.open("rb") as source_stream, destination.open("xb") as target_stream:
                created = True
                copied = 0
                while True:
                    chunk = source_stream.read(min(1024 * 1024, MAX_COPY_BYTES - copied + 1))
                    if not chunk:
                        break
                    copied += len(chunk)
                    if copied > MAX_COPY_BYTES:
                        raise ValueError(f"Recovery file exceeds the {MAX_COPY_BYTES}-byte restore limit.")
                    target_stream.write(chunk)
                target_stream.flush()
            shutil.copystat(stored, destination, follow_symlinks=False)
            stored.unlink()
            manifest.unlink()
        except Exception:
            # If the quarantine payload has already been removed, restoration
            # succeeded and only metadata cleanup failed. Preserve the restored
            # user data rather than deleting the sole remaining copy.
            if created and stored.exists():
                destination.unlink(missing_ok=True)
            raise
        return str(destination)
