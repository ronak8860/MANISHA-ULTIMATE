"""Windows Sandbox staging and static review for proposed Python skill archives.

This module never imports or executes proposal code on the host. It stages a
bounded archive for offline Windows Sandbox inspection. Installation and
execution are deliberately unavailable until a separately trusted runner exists.
"""
import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import zipfile
from xml.sax.saxutils import escape as xml_escape

MAX_ARCHIVE_BYTES = 10 * 1024 * 1024
MAX_FILES = 300
MAX_EXPANDED_BYTES = 30 * 1024 * 1024
MAX_SOURCE_BYTES = 512 * 1024
BLOCKED_IMPORTS = {
    "builtins", "ctypes", "importlib", "multiprocessing", "os", "pickle",
    "pty", "resource", "shutil", "socket", "subprocess", "sys", "winreg",
    "win32api", "win32com", "win32file", "win32process", "requests",
    "urllib", "http", "ftplib",
}
BLOCKED_CALLS = {"eval", "exec", "compile", "__import__", "breakpoint", "open", "input"}
BLOCKED_ATTRIBUTES = {
    "system", "popen", "spawn", "startfile", "remove", "rmdir", "unlink",
    "rmtree", "Popen", "run", "call", "check_call", "check_output",
}


class SkillSandboxError(ValueError):
    """Raised when a skill archive or sandbox operation is unsafe."""


def _safe_member(name):
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    return (
        bool(normalized) and bool(path.parts) and not normalized.startswith("/")
        and ".." not in path.parts and ":" not in path.parts[0]
        and not path.is_absolute()
    )


def scan_python_source(source):
    """Static AST scan; a clean result is not a proof of safety."""
    if not isinstance(source, str) or len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise SkillSandboxError("Python source exceeds the 512 KB scan limit.")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise SkillSandboxError("Python source has a syntax error.") from exc
    findings = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = ([item.name.split(".")[0] for item in node.names]
                     if isinstance(node, ast.Import) else
                     [(node.module or "").split(".")[0]])
            for name in names:
                if name in BLOCKED_IMPORTS:
                    findings.append(f"blocked import: {name}")
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in BLOCKED_CALLS:
                findings.append(f"blocked call: {node.func.id}")
            if isinstance(node.func, ast.Attribute) and node.func.attr in BLOCKED_ATTRIBUTES:
                findings.append(f"review-required attribute: {node.func.attr}")
    return {
        "passed": not findings,
        "findings": sorted(set(findings)),
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "note": "Static scanning cannot prove code safe; inspect it inside an OS-isolated sandbox.",
    }


def _windows_sandbox_path():
    candidates = [
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "WindowsSandbox.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Windows Sandbox" / "WindowsSandbox.exe",
    ]
    return next((path for path in candidates if path.is_file()), None)


class WindowsSkillSandbox:
    """Prepare a no-network, read-only-source Windows Sandbox review workspace."""

    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def prepare(self, archive_path, *, proposal_id):
        if isinstance(proposal_id, bool) or not isinstance(proposal_id, int) or proposal_id < 1:
            raise SkillSandboxError("A valid proposal ID is required.")
        archive = Path(archive_path).expanduser()
        if archive.is_symlink() or not archive.is_file():
            raise SkillSandboxError("Skill archive must be a regular, non-symlink file.")
        if archive.stat().st_size > MAX_ARCHIVE_BYTES:
            raise SkillSandboxError("Skill archive exceeds the 10 MB limit.")
        workspace = self.root / f"proposal-{proposal_id}"
        if workspace.exists():
            raise FileExistsError("A staging workspace already exists; rollback it before retrying.")
        source_dir = workspace / "source"
        output_dir = workspace / "output"
        source_dir.mkdir(parents=True)
        output_dir.mkdir()
        try:
            with zipfile.ZipFile(archive) as package:
                entries = package.infolist()
                if not 1 <= len(entries) <= MAX_FILES:
                    raise SkillSandboxError("Archive must contain between 1 and 300 files.")
                total = 0
                python_scans = []
                for entry in entries:
                    if not _safe_member(entry.filename):
                        raise SkillSandboxError("Archive contains an unsafe path.")
                    if entry.is_dir():
                        continue
                    total += entry.file_size
                    if total > MAX_EXPANDED_BYTES:
                        raise SkillSandboxError("Expanded archive exceeds 30 MB.")
                    if entry.flag_bits & 0x1:
                        raise SkillSandboxError("Encrypted archives are not supported.")
                    suffix = Path(entry.filename).suffix.casefold()
                    if suffix not in {".py", ".toml", ".txt", ".md", ".json"}:
                        raise SkillSandboxError(f"Unsupported skill file type: {suffix or '[no extension]'}.")
                    target = source_dir.joinpath(*PurePosixPath(entry.filename.replace("\\", "/")).parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    data = package.read(entry)
                    if len(data) != entry.file_size:
                        raise SkillSandboxError("Archive member size mismatch.")
                    if suffix == ".py":
                        try:
                            scan = scan_python_source(data.decode("utf-8"))
                        except UnicodeDecodeError as exc:
                            raise SkillSandboxError("Python source must be UTF-8.") from exc
                        if not scan["passed"]:
                            raise SkillSandboxError("Static scan found blocked behavior: " + "; ".join(scan["findings"]))
                        python_scans.append({"path": entry.filename, **scan})
                    with target.open("xb") as output:
                        output.write(data)
            if not python_scans:
                raise SkillSandboxError("Skill archive must contain at least one Python source file.")
            manifest = {
                "proposal_id": proposal_id,
                "source_files": sorted(
                    str(path.relative_to(source_dir)).replace("\\", "/")
                    for path in source_dir.rglob("*") if path.is_file()
                ),
                "static_review": "passed",
                "python_scans": python_scans,
                "execution_enabled": False,
                "network_enabled_in_sandbox": False,
            }
            (workspace / "review-manifest.json").write_text(
                json.dumps(manifest, indent=2), encoding="utf-8"
            )
            config_path = workspace / "review.wsb"
            host_source = xml_escape(str(source_dir))
            host_output = xml_escape(str(output_dir))
            config = (
                "<Configuration>\n"
                "  <VGpu>Disable</VGpu>\n"
                "  <Networking>Disable</Networking>\n"
                "  <ClipboardRedirection>Disable</ClipboardRedirection>\n"
                "  <PrinterRedirection>Disable</PrinterRedirection>\n"
                "  <AudioInput>Disable</AudioInput>\n"
                "  <VideoInput>Disable</VideoInput>\n"
                "  <ProtectedClient>Enable</ProtectedClient>\n"
                "  <MappedFolders>\n"
                f"    <MappedFolder><HostFolder>{host_source}</HostFolder><SandboxFolder>C:\\Review\\Source</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>\n"
                f"    <MappedFolder><HostFolder>{host_output}</HostFolder><SandboxFolder>C:\\Review\\Output</SandboxFolder><ReadOnly>false</ReadOnly></MappedFolder>\n"
                "  </MappedFolders>\n"
                "</Configuration>\n"
            )
            config_path.write_text(config, encoding="utf-8")
            return {
                "proposal_id": proposal_id, "workspace": str(workspace),
                "config": str(config_path), "manifest": manifest,
                "sandbox_available": _windows_sandbox_path() is not None,
                "status": "STAGED_FOR_ISOLATED_REVIEW",
            }
        except Exception:
            shutil.rmtree(workspace, ignore_errors=True)
            raise

    def launch_review(self, proposal_id, *, confirmed=False):
        if confirmed is not True:
            raise SkillSandboxError("Launching Windows Sandbox requires explicit confirmation.")
        workspace = self.root / f"proposal-{proposal_id}"
        config = workspace / "review.wsb"
        if not config.is_file():
            raise SkillSandboxError("No staged review workspace exists.")
        executable = _windows_sandbox_path()
        if executable is None:
            raise SkillSandboxError(
                "Windows Sandbox is unavailable. Enable the optional Windows Sandbox feature on a supported Windows edition."
            )
        subprocess.Popen([str(executable), str(config)], close_fds=True)
        return {
            "status": "SANDBOX_OPENED", "execution_enabled": False,
            "message": "Isolated review opened. Skill code is not executed or installed.",
        }

    def rollback(self, proposal_id):
        if isinstance(proposal_id, bool) or not isinstance(proposal_id, int) or proposal_id < 1:
            raise SkillSandboxError("A valid proposal ID is required.")
        workspace = self.root / f"proposal-{proposal_id}"
        if not workspace.exists():
            return {"status": "ALREADY_ABSENT"}
        if workspace.is_symlink() or workspace.resolve().parent != self.root:
            raise SkillSandboxError("Refusing to remove a path outside the sandbox workspace.")
        shutil.rmtree(workspace)
        return {"status": "ROLLED_BACK", "proposal_id": proposal_id}

    def execute(self, proposal_id, *, confirmed=False):
        raise SkillSandboxError(
            "Skill execution and installation are disabled: a separately trusted, signed runner is not yet available."
        )
