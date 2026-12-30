from pathlib import Path

from manisha.core.native_runtime import inspect_native_runtime


def test_native_runtime_is_optional_off_windows():
    result = inspect_native_runtime(native_dir="unused", platform_name="linux")
    assert result == {"status": "unsupported_platform", "modules": {}, "required": False}


def test_native_runtime_reports_missing_packaged_modules(tmp_path):
    result = inspect_native_runtime(native_dir=tmp_path, platform_name="win32",
                                    loader=lambda path: None)
    assert result["status"] == "not_packaged"
    assert set(result["modules"]) == {"manisha_native.dll", "manisha_policy.dll"}
    assert all(item["status"] == "unavailable" for item in result["modules"].values())


def test_native_runtime_accepts_only_expected_directory_and_matching_abi(tmp_path):
    for name in ("manisha_native.dll", "manisha_policy.dll"):
        (tmp_path / name).write_bytes(b"test")
    class Function:
        restype = None
        def __call__(self):
            return 1
    class Library:
        manisha_native_abi_version = Function()
        manisha_rust_policy_abi_version = Function()
    loaded = []
    def loader(path):
        loaded.append(Path(path).name)
        return Library()
    result = inspect_native_runtime(native_dir=tmp_path, platform_name="win32", loader=loader)
    assert result["status"] == "ready"
    assert set(loaded) == {"manisha_native.dll", "manisha_policy.dll"}


def test_native_runtime_reports_abi_mismatch(tmp_path):
    for name in ("manisha_native.dll", "manisha_policy.dll"):
        (tmp_path / name).write_bytes(b"test")
    class Function:
        restype = None
        def __call__(self):
            return 99
    class Library:
        manisha_native_abi_version = Function()
        manisha_rust_policy_abi_version = Function()
    result = inspect_native_runtime(native_dir=tmp_path, platform_name="win32",
                                    loader=lambda path: Library())
    assert result["status"] == "abi_mismatch"


def test_native_runtime_rejects_symlinked_module(tmp_path):
    target = tmp_path / "outside.dll"
    target.write_bytes(b"test")
    link = tmp_path / "manisha_native.dll"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        return
    result = inspect_native_runtime(native_dir=tmp_path, platform_name="win32",
                                    loader=lambda path: None)
    assert result["modules"]["manisha_native.dll"]["status"] == "unavailable"


def test_analyze_rgb_buffer_uses_versioned_native_abi(tmp_path):
    import ctypes
    from manisha.core.native_runtime import analyze_rgb_buffer

    (tmp_path / "manisha_native.dll").write_bytes(b"test")
    class Version:
        restype = None
        def __call__(self):
            return 1
    class Analyze:
        argtypes = None
        restype = None
        def __call__(self, pixels, size, width, height, channels, mean, minimum, maximum):
            ctypes.cast(mean, ctypes.POINTER(ctypes.c_uint64))[0] = 127
            ctypes.cast(minimum, ctypes.POINTER(ctypes.c_uint8))[0] = 28
            ctypes.cast(maximum, ctypes.POINTER(ctypes.c_uint8))[0] = 255
            return 0
    class Library:
        manisha_native_abi_version = Version()
        manisha_native_analyze_rgb = Analyze()

    result = analyze_rgb_buffer(
        bytes([255, 0, 0] * 4), 2, 2, native_dir=tmp_path,
        platform_name="win32", loader=lambda path: Library())
    assert result == {
        "mean_luminance": 127, "min_luminance": 28,
        "max_luminance": 255, "engine": "cpp",
    }


def test_analyze_rgb_buffer_rejects_malformed_and_oversized_buffers():
    import pytest
    from manisha.core.native_runtime import analyze_rgb_buffer

    with pytest.raises(ValueError, match="buffer size"):
        analyze_rgb_buffer(b"short", 2, 2)
    with pytest.raises(ValueError, match="safety bound"):
        analyze_rgb_buffer(b"x", 9000, 9000)
    with pytest.raises(ValueError, match="integers"):
        analyze_rgb_buffer(b"abc", True, 1)


def test_rust_policy_classifier_is_fail_safe_when_optional_dll_is_missing(tmp_path):
    from manisha.core.native_runtime import classify_protected_action

    assert classify_protected_action(
        "inventory.lookup", native_dir=tmp_path, platform_name="win32",
        loader=lambda path: None) is None
    assert classify_protected_action("", native_dir=tmp_path, platform_name="win32") is True


def test_analyze_rgb_buffer_checks_memoryview_byte_count_before_native_call():
    import pytest
    from manisha.core.native_runtime import analyze_rgb_buffer

    non_contiguous = memoryview(bytearray(range(12)))[::2]
    with pytest.raises(ValueError, match="buffer size"):
        analyze_rgb_buffer(non_contiguous, 2, 2, 3)


def test_analyze_rgb_buffer_rejects_boolean_channels():
    import pytest
    from manisha.core.native_runtime import analyze_rgb_buffer

    with pytest.raises(ValueError, match="integers"):
        analyze_rgb_buffer(b"abc", 1, 1, True)
