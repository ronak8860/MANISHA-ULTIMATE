import zipfile
import pytest

from manisha.core.skill_sandbox import (
    SkillSandboxError, WindowsSkillSandbox, scan_python_source,
)


def _archive(path, members):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)


def test_static_scanner_accepts_simple_declarative_skill():
    result = scan_python_source("def summarize(items):\n    return len(items)\n")
    assert result["passed"] is True
    assert len(result["source_sha256"]) == 64


@pytest.mark.parametrize("source", [
    "import subprocess",
    "from socket import socket",
    "eval('1 + 1')",
    "exec('print(1)')",
    "import ctypes",
])
def test_static_scanner_blocks_high_risk_operations(source):
    result = scan_python_source(source)
    assert result["passed"] is False
    assert result["findings"]


def test_prepare_stages_safe_archive_and_disables_sandbox_network(tmp_path, monkeypatch):
    archive = tmp_path / "skill.zip"
    _archive(archive, {"skill.py": "def run(data):\n    return data\n", "README.md": "review"})
    sandbox = WindowsSkillSandbox(tmp_path / "sandbox")
    result = sandbox.prepare(archive, proposal_id=3)
    config = (tmp_path / "sandbox/proposal-3/review.wsb").read_text()
    assert result["status"] == "STAGED_FOR_ISOLATED_REVIEW"
    assert "<Networking>Disable</Networking>" in config
    assert "<ReadOnly>true</ReadOnly>" in config
    assert result["manifest"]["execution_enabled"] is False
    assert result["manifest"]["python_scans"][0]["source_sha256"]


def test_prepare_rejects_path_traversal_and_rolls_back_partial_workspace(tmp_path):
    archive = tmp_path / "bad.zip"
    _archive(archive, {"../escape.py": "print('x')"})
    sandbox = WindowsSkillSandbox(tmp_path / "sandbox")
    with pytest.raises(SkillSandboxError, match="unsafe path"):
        sandbox.prepare(archive, proposal_id=4)
    assert not (tmp_path / "sandbox/proposal-4").exists()
    assert not (tmp_path / "escape.py").exists()


def test_prepare_rejects_blocked_code_and_rolls_back(tmp_path):
    archive = tmp_path / "bad.zip"
    _archive(archive, {"skill.py": "import subprocess"})
    sandbox = WindowsSkillSandbox(tmp_path / "sandbox")
    with pytest.raises(SkillSandboxError, match="Static scan"):
        sandbox.prepare(archive, proposal_id=5)
    assert not (tmp_path / "sandbox/proposal-5").exists()


def test_launch_requires_confirmation_and_windows_sandbox(tmp_path, monkeypatch):
    archive = tmp_path / "skill.zip"
    _archive(archive, {"skill.py": "def run(): return 1"})
    sandbox = WindowsSkillSandbox(tmp_path / "sandbox")
    sandbox.prepare(archive, proposal_id=6)
    with pytest.raises(SkillSandboxError, match="explicit confirmation"):
        sandbox.launch_review(6)
    monkeypatch.setattr("manisha.core.skill_sandbox._windows_sandbox_path", lambda: None)
    with pytest.raises(SkillSandboxError, match="unavailable"):
        sandbox.launch_review(6, confirmed=True)


def test_execution_is_never_enabled_even_after_approval(tmp_path):
    sandbox = WindowsSkillSandbox(tmp_path / "sandbox")
    with pytest.raises(SkillSandboxError, match="execution and installation are disabled"):
        sandbox.execute(1, confirmed=True)


def test_rollback_removes_only_the_proposal_workspace(tmp_path):
    archive = tmp_path / "skill.zip"
    _archive(archive, {"skill.py": "def run(): return 1"})
    sandbox = WindowsSkillSandbox(tmp_path / "sandbox")
    sandbox.prepare(archive, proposal_id=7)
    assert sandbox.rollback(7)["status"] == "ROLLED_BACK"
    assert sandbox.rollback(7)["status"] == "ALREADY_ABSENT"


def test_prepare_requires_at_least_one_python_source(tmp_path):
    archive = tmp_path / "docs_only.zip"
    _archive(archive, {"README.md": "No executable source"})
    sandbox = WindowsSkillSandbox(tmp_path / "sandbox")
    with pytest.raises(SkillSandboxError, match="at least one Python source"):
        sandbox.prepare(archive, proposal_id=8)
    assert not (tmp_path / "sandbox/proposal-8").exists()
