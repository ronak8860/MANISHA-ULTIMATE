import pytest

from manisha.core.permissions import evaluate_permission


def test_level_zero_is_advice_only():
    result = evaluate_permission({"kind": "read", "scope": "local"}, autonomy_level=0)
    assert result["decision"] == "deny"
    assert result["reason"] == "Autonomy level 0 is advice-only."


def test_level_one_allows_read_only_actions():
    result = evaluate_permission({"kind": "read", "scope": "local"}, autonomy_level=1)
    assert result["decision"] == "allow"


def test_level_one_rejects_local_changes():
    result = evaluate_permission({"kind": "write", "scope": "local", "reversible": True}, autonomy_level=1)
    assert result["decision"] == "deny"


def test_level_two_allows_reversible_local_change():
    result = evaluate_permission({"kind": "write", "scope": "local", "reversible": True}, autonomy_level=2)
    assert result["decision"] == "allow"


def test_external_action_requires_level_three_and_explicit_approval():
    action = {"kind": "write", "scope": "external", "consequential": True}
    assert evaluate_permission(action, autonomy_level=2)["decision"] == "deny"
    result = evaluate_permission(action, autonomy_level=3)
    assert result["decision"] == "approval_required"
    assert evaluate_permission(action, autonomy_level=3, approved=True)["decision"] == "allow"


def test_scheduled_action_requires_level_four_and_approval():
    action = {"kind": "scheduled", "scope": "external"}
    assert evaluate_permission(action, autonomy_level=3)["decision"] == "deny"
    assert evaluate_permission(action, autonomy_level=4)["decision"] == "approval_required"
    assert evaluate_permission(action, autonomy_level=4, approved=True)["decision"] == "allow"


@pytest.mark.parametrize("action", [
    {"kind": "execute_arbitrary_code", "scope": "local"},
    {"kind": "disable_security", "scope": "local"},
])
def test_dangerous_actions_are_always_denied(action):
    result = evaluate_permission(action, autonomy_level=4, approved=True)
    assert result["decision"] == "deny"



def test_explicit_local_cancel_requires_level_two():
    action = {"kind": "cancel", "scope": "local", "reversible": False}
    assert evaluate_permission(action, autonomy_level=1)["decision"] == "deny"
    assert evaluate_permission(action, autonomy_level=2)["decision"] == "allow"
    assert evaluate_permission(
        {"kind": "cancel", "scope": "external"}, autonomy_level=4, approved=True
    )["decision"] == "deny"



def test_level_one_allows_allowlisted_app_launch():
    result = evaluate_permission({"kind": "launch_app", "scope": "local"}, autonomy_level=1)
    assert result["decision"] == "allow"


def test_level_zero_rejects_app_launch():
    result = evaluate_permission({"kind": "launch_app", "scope": "local"}, autonomy_level=0)
    assert result["decision"] == "deny"


@pytest.mark.parametrize("approved", ["yes", 1, [], {}, None])
def test_permission_gate_rejects_non_boolean_approval_flags(approved):
    result = evaluate_permission(
        {"kind": "write", "scope": "external"}, autonomy_level=3, approved=approved
    )
    assert result["decision"] == "deny"


@pytest.mark.parametrize("action", [
    {"kind": "read", "scope": "local", "consequential": "yes"},
    {"kind": "write", "scope": "local", "reversible": 1},
    {"kind": "write", "scope": "local", "consequential": []},
    {"kind": "read", "scope": "local", "unexpected": True},
    {"kind": [], "scope": "local"},
    {"kind": "read", "scope": []},
])
def test_permission_gate_rejects_malformed_action_contracts(action):
    result = evaluate_permission(action, autonomy_level=4, approved=True)
    assert result["decision"] == "deny"
