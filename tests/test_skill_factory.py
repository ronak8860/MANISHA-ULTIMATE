import pytest

from manisha.core.skill_factory import (
    SkillProposalError,
    SkillProposalStore,
    validate_skill_proposal,
)


def valid_proposal():
    return {
        "name": "Dispatch Report Helper",
        "summary": "Builds a dispatch summary from a user-selected workbook.",
        "capabilities": ["excel.read_range", "excel.add_chart"],
        "dependencies": ["openpyxl"],
        "permissions": ["read_files", "local_compute"],
        "test_plan": ["Reject missing workbook", "Verify output copy is created"],
        "rollback_plan": "Disable the proposal and remove its isolated sandbox folder.",
    }


def test_validate_skill_proposal_normalizes_and_limits_capabilities():
    result = validate_skill_proposal(valid_proposal())
    assert result["name"] == "Dispatch Report Helper"
    assert result["capabilities"] == ["excel.add_chart", "excel.read_range"]
    assert result["permissions"] == ["local_compute", "read_files"]


@pytest.mark.parametrize("change", [
    {"name": "../run-command"}, {"summary": ""},
    {"capabilities": ["shell.exec"]}, {"dependencies": ["../../evil"]},
    {"permissions": ["payments"]}, {"permissions": ["secrets_access"]},
    {"test_plan": []}, {"rollback_plan": ""},
])
def test_validate_skill_proposal_rejects_unsafe_or_incomplete_proposals(change):
    proposal = valid_proposal()
    proposal.update(change)
    with pytest.raises(SkillProposalError):
        validate_skill_proposal(proposal)


def test_validate_skill_proposal_rejects_unknown_fields_and_oversized_lists():
    proposal = valid_proposal()
    proposal["source_code"] = "print('not allowed')"
    with pytest.raises(SkillProposalError):
        validate_skill_proposal(proposal)
    proposal = valid_proposal()
    proposal["dependencies"] = ["package"] * 21
    with pytest.raises(SkillProposalError):
        validate_skill_proposal(proposal)


def test_proposals_persist_and_require_explicit_review_confirmation(tmp_path):
    path = tmp_path / "skills.sqlite3"
    store = SkillProposalStore(path)
    proposal_id = store.propose(**valid_proposal())
    assert store.get(proposal_id)["status"] == "PROPOSED"
    with pytest.raises(SkillProposalError, match="explicit confirmation"):
        store.review(proposal_id, "APPROVED_FOR_SANDBOX", "Reviewed")
    approved = store.review(
        proposal_id, "APPROVED_FOR_SANDBOX", "Tests and permissions reviewed.",
        confirmed=True,
    )
    assert approved["status"] == "APPROVED_FOR_SANDBOX"
    assert approved["review_note"] == "Tests and permissions reviewed."
    store.close()
    reopened = SkillProposalStore(path)
    assert reopened.get(proposal_id)["status"] == "APPROVED_FOR_SANDBOX"


def test_rejected_proposal_is_terminal_and_approval_does_not_install_code(tmp_path):
    store = SkillProposalStore(tmp_path / "skills.sqlite3")
    proposal_id = store.propose(**valid_proposal())
    rejected = store.review(
        proposal_id, "REJECTED", "Insufficient rollback plan.", confirmed=True,
    )
    assert rejected["status"] == "REJECTED"
    assert rejected["installed"] is False
    with pytest.raises(SkillProposalError, match="already reviewed"):
        store.review(
            proposal_id, "APPROVED_FOR_SANDBOX", "Change decision.", confirmed=True,
        )
    assert store.list()[0]["installed"] is False
