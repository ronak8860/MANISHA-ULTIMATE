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
