"""Safe Windows application launch, adapted from OpenUltron's PC control.

The fixed application aliases and Start Menu shortcut discovery follow
OpenUltron (Apache-2.0); MANISHA adds strict name validation and ambiguity
handling. See third_party/openultron/LICENSE and NOTICE.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path


_DISPLAY_NAMES = {
    "chrome.exe": "Chrome",
    "msedge.exe": "Microsoft Edge",
    "notepad.exe": "Notepad",
    "calc.exe": "Calculator",
    "mspaint.exe": "Paint",
    "explorer.exe": "File Explorer",
    "ms-settings:": "Settings",
    "taskmgr.exe": "Task Manager",
    "wt.exe": "Terminal",
    "cmd.exe": "Command Prompt",
    "powershell.exe": "PowerShell",
    "code": "Visual Studio Code",
    "control.exe": "Control Panel",
}


_ALIASES = {
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "files": "explorer.exe",
    "settings": "ms-settings:",
    "task manager": "taskmgr.exe",
    "terminal": "wt.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "powershell": "powershell.exe",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "control panel": "control.exe",
}


def _normalize_app_name(name: str) -> str:
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
        raise ValueError("Application name must contain 1–120 characters.")
    target = name.strip()
    if any(ord(char) < 32 for char in target) or any(ch in target for ch in ("/", "\\")):
        raise ValueError("Application name must be a plain app name, not a path or command.")
    key = re.sub(
        r"^(the|my)\s+|\s+(browser|app|application|program)$",
        "",
        target.casefold(),
    ).strip()
    if not key:
        raise ValueError("Application name is empty after normalization.")
    return key


def _start_menu_shortcuts(env: dict[str, str]) -> dict[str, Path]:
    """Return Start Menu shortcut paths by display name (OpenUltron pattern)."""
    roots = []
    for variable in ("ProgramData", "APPDATA"):
        base = env.get(variable)
        if base:
            roots.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    found: dict[str, Path] = {}
    scanned = 0
    for root in roots:
        if not root.exists():
            continue
        for shortcut in root.rglob("*.lnk"):
            scanned += 1
            if scanned > 5000:
                return found
            found.setdefault(shortcut.stem.casefold(), shortcut)
    return found


def open_windows_app(name: str, *, startfile=None, env=None, check_task=None) -> dict[str, str]:
    """Open one allowlisted Windows app or one uniquely matched Start Menu shortcut.

    No shell, command interpreter, user-supplied executable path, or arguments
    are accepted. A partial shortcut name must resolve to exactly one app.
    """
    if sys.platform != "win32" and startfile is None:
        raise OSError("Windows application launching is available only on Windows.")
    key = _normalize_app_name(name)
    opener = startfile or getattr(os, "startfile", None)
    if not callable(opener):
        raise OSError("Windows ShellExecute is not available in this runtime.")

    fixed_target = _ALIASES.get(key)
    if fixed_target:
        if callable(check_task):
            check_task()
        opener(fixed_target)
        return {"opened": _DISPLAY_NAMES.get(fixed_target, name.strip()), "target": fixed_target}

    shortcuts = _start_menu_shortcuts(os.environ if env is None else env)
    exact = shortcuts.get(key)
    if exact is not None:
        if callable(check_task):
            check_task()
        opener(str(exact))
        return {"opened": exact.stem, "target": str(exact)}

    partial = sorted(
        (path for label, path in shortcuts.items() if key in label),
        key=lambda path: (len(path.stem), path.stem.casefold()),
    )
    if len(partial) > 1:
        choices = ", ".join(path.stem for path in partial[:5])
        raise ValueError(f"Application name is ambiguous; matching Start Menu apps: {choices}.")
    if len(partial) == 1:
        if callable(check_task):
            check_task()
        opener(str(partial[0]))
        return {"opened": partial[0].stem, "target": str(partial[0])}
    raise FileNotFoundError(f"MANISHA could not find an app called {name.strip()} on this PC.")
