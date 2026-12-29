import pytest

from manisha.core.app_launcher import AppLaunchError, launch_app


def test_launches_only_the_resolved_allowlisted_executable():
    calls = []
    result = launch_app(
        "Excel",
        resolver=lambda name: r"C:\\Program Files\\Microsoft Office\\EXCEL.EXE",
        launcher=lambda argv, **kwargs: calls.append((argv, kwargs)),
    )
    assert result == "Excel"
    assert calls == [([r"C:\\Program Files\\Microsoft Office\\EXCEL.EXE"], {"close_fds": True})]


def test_rejects_unknown_application_without_launching():
    calls = []
    with pytest.raises(AppLaunchError, match="not in MANISHA"):
        launch_app("PowerShell", resolver=lambda name: None,
                   launcher=lambda *args, **kwargs: calls.append(args))
    assert calls == []


def test_reports_missing_installed_application():
    with pytest.raises(AppLaunchError, match="could not find"):
        launch_app("Excel", resolver=lambda name: None,
                   launcher=lambda *args, **kwargs: None)


def test_normalizes_application_aliases():
    calls = []
    result = launch_app("  ms word  ", resolver=lambda name: "WINWORD.EXE",
                        launcher=lambda argv, **kwargs: calls.append(argv))
    assert result == "Word"
    assert calls == [["WINWORD.EXE"]]


def test_parses_only_explicit_open_commands():
    from manisha.core.app_launcher import parse_launch_command
    assert parse_launch_command("Please open Excel") == "excel"
    assert parse_launch_command("start ms word") == "ms word"
    assert parse_launch_command("open my downloads folder") is None
    assert parse_launch_command("delete Excel") is None
