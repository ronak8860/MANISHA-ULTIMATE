"""Optional native-module discovery and ABI diagnostics."""
from __future__ import annotations
import ctypes
from pathlib import Path
import sys

EXPECTED_ABI = 1
MODULE_NAMES = ("manisha_native.dll", "manisha_policy.dll")

def _default_native_dir() -> Path:
    if getattr(sys, "frozen", False):
        extraction_dir = getattr(sys, "_MEIPASS", None)
        if extraction_dir:
            return Path(extraction_dir) / "native"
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


def _load_packaged_module(name, *, native_dir=None, platform_name=None, loader=None):
    """Load only a fixed, ABI-checked DLL from MANISHA's packaged native folder."""
    platform_name = platform_name or sys.platform
    if platform_name != "win32" or name not in MODULE_NAMES:
        return None
    directory = Path(native_dir) if native_dir is not None else _default_native_dir()
    try:
        root = directory.resolve(strict=True)
        candidate = root / name
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
        if not root.is_dir() or not resolved.is_file() or candidate.is_symlink():
            return None
        load = loader or getattr(ctypes, "WinDLL", None)
        if load is None:
            return None
        library = load(str(resolved))
        symbol = ("manisha_native_abi_version" if name == MODULE_NAMES[0]
                  else "manisha_rust_policy_abi_version")
        version_fn = getattr(library, symbol)
        version_fn.restype = ctypes.c_uint32
        if int(version_fn()) != EXPECTED_ABI:
            return None
        return library
    except (OSError, RuntimeError, ValueError, AttributeError):
        return None


def analyze_rgb_buffer(pixels, width, height, channels=3, *,
                       native_dir=None, platform_name=None, loader=None):
    """Return native luminance statistics, or None when the optional DLL is absent."""
    if not isinstance(pixels, (bytes, bytearray, memoryview)):
        raise ValueError("Image pixels must be a bytes-like buffer.")
    try:
        pixel_view = memoryview(pixels)
    except TypeError as exc:
        raise ValueError("Image pixels must expose a byte buffer.") from exc
    if any(isinstance(value, bool) or not isinstance(value, int)
           for value in (width, height, channels)):
        raise ValueError("Image dimensions and channels must be integers.")
    if width < 1 or height < 1 or channels not in (3, 4):
        raise ValueError("RGB image dimensions or channel count are invalid.")
    count = width * height
    expected_bytes = count * channels
    max_bytes = 64 * 1024 * 1024 * 4
    if (count > 64 * 1024 * 1024 or expected_bytes > max_bytes
            or pixel_view.nbytes != expected_bytes):
        raise ValueError("Image buffer size is invalid or exceeds the safety bound.")
    # Copy only after dimensions and the view's actual byte count are bounded.
    try:
        pixels = pixel_view.tobytes()
    except (TypeError, ValueError, BufferError) as exc:
        raise ValueError("Image pixel buffer could not be read safely.") from exc
    library = _load_packaged_module(
        "manisha_native.dll", native_dir=native_dir,
        platform_name=platform_name, loader=loader)
    if library is None:
        return None
    try:
        function = library.manisha_native_analyze_rgb
        function.argtypes = [
            ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t,
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(ctypes.c_uint8),
            ctypes.POINTER(ctypes.c_uint8),
        ]
        function.restype = ctypes.c_int
        buffer = (ctypes.c_uint8 * len(pixels)).from_buffer_copy(pixels)
        mean = ctypes.c_uint64()
        minimum = ctypes.c_uint8()
        maximum = ctypes.c_uint8()
        status = function(buffer, len(pixels), width, height, channels,
                          ctypes.byref(mean), ctypes.byref(minimum),
                          ctypes.byref(maximum))
        if status != 0:
            raise RuntimeError("Native image analysis rejected the pixel buffer.")
        return {"mean_luminance": int(mean.value),
                "min_luminance": int(minimum.value),
                "max_luminance": int(maximum.value), "engine": "cpp"}
    except (AttributeError, OSError, TypeError, ValueError) as exc:
        raise RuntimeError("Native image analysis failed safely.") from exc


def classify_protected_action(action_name, *, native_dir=None,
                              platform_name=None, loader=None):
    """Rust may add a denial, but never grants permission or replaces Python policy."""
    if not isinstance(action_name, str) or not action_name or len(action_name) > 256:
        return True
    library = _load_packaged_module(
        "manisha_policy.dll", native_dir=native_dir,
        platform_name=platform_name, loader=loader)
    if library is None:
        return None
    try:
        function = library.manisha_rust_is_protected_action
        function.argtypes = [ctypes.c_char_p]
        function.restype = ctypes.c_uint8
        return int(function(action_name.encode("utf-8"))) != 0
    except (AttributeError, OSError, UnicodeError, TypeError, ValueError):
        return None
