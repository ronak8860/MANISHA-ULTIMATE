"""Allowlisted Windows application launcher; never executes user-supplied commands."""
import os
import shutil
import subprocess
from pathlib import Path

from manisha.core.permissions import evaluate_permission


class AppLaunchError(RuntimeError):
    """Raised when an application cannot be safely launched."""


_APPS = {
    "excel": ("Excel", "EXCEL.EXE", "excel.exe"),
    "word": ("Word", "WINWORD.EXE", "winword.exe"),
    "ms word": ("Word", "WINWORD.EXE", "winword.exe"),
    "powerpoint": ("PowerPoint", "POWERPNT.EXE", "powerpnt.exe"),
    "notepad": ("Notepad", "notepad.exe", "notepad.exe"),
    "calculator": ("Calculator", "calc.exe", "calc.exe"),
    "calc": ("Calculator", "calc.exe", "calc.exe"),
    "file explorer": ("File Explorer", "explorer.exe", "explorer.exe"),
    "explorer": ("File Explorer", "explorer.exe", "explorer.exe"),
    "chrome": ("Google Chrome", "chrome.exe", "chrome.exe"),
    "edge": ("Microsoft Edge", "msedge.exe", "msedge.exe"),
}


def _candidate_paths(executable):
    roots = [
        os.environ.get("PROGRAMFILES", ""),
        os.environ.get("PROGRAMFILES(X86)", ""),
        os.environ.get("LOCALAPPDATA", ""),
    ]
    office_dirs = ("Microsoft Office/root/Office16", "Microsoft Office/Office16")
    for root in roots:
        if not root:
            continue
        if executable.lower() in {"excel.exe", "winword.exe", "powerpnt.exe"}:
            for office_dir in office_dirs:
                yield Path(root) / office_dir / executable
        if executable.lower() == "chrome.exe":
            yield Path(root) / "Google/Chrome/Application" / executable
        if executable.lower() == "msedge.exe":
            yield Path(root) / "Microsoft/Edge/Application" / executable


def resolve_executable(app_name):
    """Resolve only a known executable; return None if it is not installed."""
    entry = _APPS.get(app_name.strip().casefold())
    if entry is None:
        return None
    _, executable, path_name = entry
    found = shutil.which(path_name)
    if found:
        return found
    for candidate in _candidate_paths(executable):
        if candidate.is_file():
            return str(candidate)
    return None


def launch_app(app_name, autonomy_level=1, resolver=resolve_executable,
               launcher=subprocess.Popen):
    """Launch a known desktop app without a shell or arbitrary arguments."""
    key = str(app_name).strip().casefold()
    entry = _APPS.get(key)
    if entry is None:
        raise AppLaunchError("This application is not in MANISHA's safe app list.")
    display_name = entry[0]
    decision = evaluate_permission(
        {"kind": "launch_app", "scope": "local", "reversible": True},
        autonomy_level=autonomy_level,
    )
    if decision["decision"] != "allow":
        raise AppLaunchError(decision["reason"])
    executable = resolver(key)
    if not executable:
        raise AppLaunchError(f"{display_name} could not find an installed executable on this computer.")
    try:
        launcher([str(executable)], close_fds=True)
    except OSError as exc:
        raise AppLaunchError(f"Windows could not open {display_name}: {exc}") from exc
    return display_name


def parse_launch_command(message):
    """Return an allowlisted app key only for an explicit launch command."""
    import re

    text = str(message).strip()
    match = re.fullmatch(
        r"(?:please\s+)?(?:open|start|launch)\s+(?:the\s+)?"
        r"(excel|ms\s+word|word|powerpoint|notepad|calculator|calc|"
        r"file\s+explorer|explorer|chrome|edge)[.!?]*",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    return " ".join(match.group(1).casefold().split())
