from pathlib import Path

import pytest

from manisha.core.windows_apps import open_windows_app


def test_open_app_normalizes_spoken_alias_and_uses_fixed_target():
    opened = []
    result = open_windows_app("the Calculator app", startfile=opened.append, env={})
    assert opened == ["calc.exe"]
    assert result == {"opened": "Calculator", "target": "calc.exe"}


def test_open_app_uses_start_menu_shortcut_for_installed_program(tmp_path):
    program = tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Vendor" / "Warehouse Tool.lnk"
    program.parent.mkdir(parents=True)
    program.write_text("shortcut placeholder")
    opened = []
    env = {
        "ProgramData": str(tmp_path / "missing-system"),
        "APPDATA": str(tmp_path),
    }
    result = open_windows_app("Warehouse Tool", startfile=opened.append, env=env)
    assert opened == [str(program)]
    assert result["opened"] == "Warehouse Tool"


def test_open_app_refuses_ambiguous_partial_start_menu_matches(tmp_path):
    root = tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    root.mkdir(parents=True)
    for name in ("Warehouse Tool.lnk", "Warehouse Tools Admin.lnk"):
        (root / name).write_text("shortcut placeholder")
    env = {"ProgramData": str(tmp_path / "missing"), "APPDATA": str(tmp_path)}
    with pytest.raises(ValueError, match="ambiguous"):
        open_windows_app("Warehouse", startfile=lambda _path: None, env=env)


@pytest.mark.parametrize("name", ["", "../notepad.exe", "C:\\Windows\\System32", "x" * 121])
def test_open_app_rejects_invalid_names(name):
    with pytest.raises(ValueError):
        open_windows_app(name, startfile=lambda _path: None, env={})


def test_open_app_reports_unknown_program_without_launching():
    opened = []
    with pytest.raises(FileNotFoundError, match="could not find"):
        open_windows_app("Unknown Local Program", startfile=opened.append, env={})
    assert opened == []



def test_open_app_rechecks_task_before_shell_launch():
    from manisha.core.task_session import TaskSession

    session = TaskSession()
    opened = []
    result = open_windows_app(
        "Calculator",
        startfile=opened.append,
        env={},
        check_task=session.raise_if_stopped,
    )
    assert result["target"] == "calc.exe"
    assert opened == ["calc.exe"]


def test_open_app_does_not_launch_after_task_is_cancelled():
    from manisha.core.task_session import TaskCancelledError, TaskSession

    session = TaskSession()
    session.stop("user_input_takeover")
    opened = []
    with pytest.raises(TaskCancelledError):
        open_windows_app(
            "Calculator",
            startfile=opened.append,
            env={},
            check_task=session.raise_if_stopped,
        )
    assert opened == []
