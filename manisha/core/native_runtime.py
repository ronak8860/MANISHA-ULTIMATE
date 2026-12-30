"""Optional native-module discovery and ABI diagnostics.

The Python application remains fully functional when native modules are absent.
This loader only accepts the two expected DLL names from the packaged native/bin
directory; it never loads a path supplied by a task, model, or user prompt.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import sys


EXPECTED_ABI = 1
MODULE_NAMES = ("manisha_native.dll", "manisha_policy.dll")


def _default_native_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "native"
    return Path(__file__).resolve().parents[2] / "native" / "bin"


def inspect_native_runtime(*, native_dir: str | Path | None = None,
                           platform_name: str | None = None, loader=None) -> dict:
    """Return safe module availability details without failing app startup."""
    platform_name = platform_name or sys.platform
    if platform_name != "win32":
        return {"status": "unsupported_platform", "modules": {}, "required": False}
    directory = Path(native_dir) if native_dir is not None else _default_native_dir()
    try:
        root = directory.resolve(strict=True)
        if not root.is_dir():
            raise OSError("native module directory is not a directory")
    except (OSError, RuntimeError):
        return {"status": "not_packaged", "modules": {}, "required": False}

    load = loader or getattr(ctypes, "WinDLL", None)
    if load is None:
        return {"status": "loader_unavailable", "modules": {}, "required": False}

    modules = {}
    for name in MODULE_NAMES:
        candidate = root / name
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(root)
            if not resolved.is_file() or candidate.is_symlink():
                raise OSError("module is not a regular packaged file")
            library = load(str(resolved))
            symbol = ("manisha_native_abi_version" if name == MODULE_NAMES[0]
                      else "manisha_rust_policy_abi_version")
            version_fn = getattr(library, symbol)
            version_fn.restype = ctypes.c_uint32
            version = int(version_fn())
            modules[name] = {"status": "available" if version == EXPECTED_ABI else "abi_mismatch",
                             "abi_version": version}
        except (OSError, RuntimeError, ValueError, AttributeError):
            modules[name] = {"status": "unavailable", "abi_version": None}

    states = {item["status"] for item in modules.values()}
    if states == {"available"}:
        status = "ready"
    elif "abi_mismatch" in states:
        status = "abi_mismatch"
    elif "available" in states:
        status = "partially_available"
    else:
        status = "not_packaged"
    return {"status": status, "modules": modules, "required": False}
