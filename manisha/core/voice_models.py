"""Safe downloader and installer for the official small Vosk speech models."""
import os
import shutil
import stat
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

MODEL_CATALOG = {
    "hindi": {
        "model_id": "vosk-model-small-hi-0.22",
        "url": "https://alphacephei.com/vosk/models/vosk-model-small-hi-0.22.zip",
        "size_mb": 42,
    },
    "english": {
        "model_id": "vosk-model-small-en-us-0.15",
        "url": "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip",
        "size_mb": 40,
    },
}
MAX_DOWNLOAD_BYTES = 80 * 1024 * 1024
MAX_UNPACKED_BYTES = 256 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200
REQUIRED_FILES = (
    "am/final.mdl",
    "conf/mfcc.conf",
    "conf/model.conf",
    "graph/phones.txt",
    "graph/words.txt",
)


def is_valid_model(path):
    """Return true only for a model directory with the required Vosk files."""
    root = Path(path)
    return root.is_dir() and all((root / name).is_file() for name in REQUIRED_FILES)


def _safe_member_path(info, model_id):
    name = info.filename
    if not name or "\\" in name:
        raise ValueError("Model archive contains an unsafe path.")
    relative = PurePosixPath(name)
    raw_parts = name.rstrip("/").split("/")
    if relative.is_absolute() or any(part in {"", ".", ".."} for part in raw_parts) or any(part in {"", ".", ".."} for part in relative.parts):
        raise ValueError("Model archive contains an unsafe path.")
    if not relative.parts or relative.parts[0] != model_id or ":" in relative.parts[0]:
        raise ValueError("Model archive contains an unexpected top-level folder.")
    mode = info.external_attr >> 16
    file_type = stat.S_IFMT(mode)
    if file_type not in {0, stat.S_IFREG, stat.S_IFDIR}:
        raise ValueError("Model archive contains an unsupported special file.")
    if info.flag_bits & 0x1:
        raise ValueError("Encrypted model archive members are not supported.")
    if info.file_size < 0 or info.compress_size < 0:
        raise ValueError("Model archive contains invalid file sizes.")
    if (not info.is_dir() and info.file_size > 1024 * 1024
            and (info.compress_size == 0
                 or info.file_size > info.compress_size * MAX_COMPRESSION_RATIO)):
        raise ValueError("Model archive contains an unsafe compression ratio.")
    return relative


def download_and_install_model(language, destination, progress=None):
    """Download a fixed official model, validate it, then atomically install it.

    Only catalog URLs are accepted. Archive paths, symbolic links, download size,
    expanded size, and the final model structure are validated before activation.
    """
    if language not in MODEL_CATALOG:
        raise ValueError(f"Unsupported voice model language: {language}")
    spec = MODEL_CATALOG[language]
    root = Path(destination)
    root.mkdir(parents=True, exist_ok=True)
    target = root / spec["model_id"]
    if is_valid_model(target):
        return target
    if target.exists():
        raise FileExistsError(
            "An incomplete voice model folder already exists. Rename or move it "
            "manually before downloading a fresh model; MANISHA will not delete it."
        )

    request = urllib.request.Request(
        spec["url"], headers={"User-Agent": "MANISHA-Voice-Model-Setup/1.0"}
    )
    with tempfile.TemporaryDirectory(prefix="manisha-voice-", dir=root) as temp:
        temp_root = Path(temp)
        archive_path = temp_root / "model.zip"
        received = 0
        with urllib.request.urlopen(request, timeout=30) as response:
            final_url = response.geturl() if callable(getattr(response, "geturl", None)) else spec["url"]
            parsed_final = urlsplit(final_url)
            if (parsed_final.scheme != "https"
                    or (parsed_final.hostname or "").casefold() != "alphacephei.com"
                    or parsed_final.username or parsed_final.password):
                raise ValueError("Voice model download redirected away from the official HTTPS host.")
            length_header = response.headers.get("Content-Length")
            if length_header:
                try:
                    declared = int(length_header)
                except (TypeError, ValueError):
                    raise ValueError("Model server returned an invalid file size.")
                if declared <= 0 or declared > MAX_DOWNLOAD_BYTES:
                    raise ValueError("Model archive exceeds the allowed download size.")
            else:
                declared = 0
            with archive_path.open("wb") as output:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > MAX_DOWNLOAD_BYTES:
                        raise ValueError("Model archive exceeds the allowed download size.")
                    output.write(chunk)
                    if progress:
                        progress(received, declared)

        staging = temp_root / "extracted"
        staging.mkdir()
        unpacked = 0
        try:
            with zipfile.ZipFile(archive_path) as archive:
                members = archive.infolist()
                if not members or len(members) > 5000:
                    raise ValueError("Model archive has an invalid file list.")
                seen_members = set()
                for info in members:
                    relative = _safe_member_path(info, spec["model_id"])
                    normalized_name = relative.as_posix().rstrip("/")
                    if normalized_name in seen_members:
                        raise ValueError("Model archive contains a duplicate member path.")
                    seen_members.add(normalized_name)
                    unpacked += info.file_size
                    if unpacked > MAX_UNPACKED_BYTES:
                        raise ValueError("Model archive expands beyond the allowed size.")
                    destination_path = staging.joinpath(*relative.parts)
                    if info.is_dir():
                        destination_path.mkdir(parents=True, exist_ok=True)
                        continue
                    destination_path.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info, "r") as source, destination_path.open("wb") as output:
                        shutil.copyfileobj(source, output, length=64 * 1024)
        except zipfile.BadZipFile as exc:
            raise ValueError("Downloaded voice model is not a valid ZIP archive.") from exc

        staged_model = staging / spec["model_id"]
        if not is_valid_model(staged_model):
            raise ValueError("Downloaded archive is missing required Vosk model files.")
        # Never delete or replace a pre-existing folder.
        os.replace(staged_model, target)
    return target
