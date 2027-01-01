import pytest

from manisha.core.full_control import evaluate_full_control_action



def test_explicit_cancel_is_allowed_only_inside_active_full_control_task():
    action = {"kind": "cancel", "scope": "local", "reversible": False}
    assert evaluate_full_control_action(
        action, enabled=True, task_active=True
    )["decision"] == "allow"
    assert evaluate_full_control_action(
        action, enabled=True, task_active=False
    )["decision"] == "deny"
    assert evaluate_full_control_action(
        action, enabled=True, task_active=True, emergency_stopped=True
    )["decision"] == "deny"



@pytest.mark.parametrize("action", [
    {"kind": "read", "scope": "local"},
    {"kind": "launch_app", "scope": "local"},
    {"kind": "write", "scope": "local", "reversible": True},
])
def test_full_control_allows_routine_task_actions_without_repeat_approval(action):
    result = evaluate_full_control_action(action, enabled=True, task_active=True)
    assert result["decision"] == "allow"


@pytest.mark.parametrize("kind", ["payment", "credential", "password"])
def test_full_control_never_auto_approves_payment_or_credentials(kind):
    result = evaluate_full_control_action(
        {"kind": kind, "scope": "external"}, enabled=True, task_active=True, approved=True
    )
    assert result["decision"] == "deny"


@pytest.mark.parametrize("kind", [
    "permanent_delete", "external_send", "install_software", "admin_change", "share_data"
])
def test_non_payment_task_actions_do_not_require_repeat_approval(kind):
    action = {"kind": kind, "scope": "external"}
    result = evaluate_full_control_action(action, enabled=True, task_active=True)
    assert result["decision"] == "allow"


@pytest.mark.parametrize("kind", ["external_send", "install_software", "admin_change",
                                  "share_data", "permanent_delete", "scheduled"])
def test_known_task_action_kinds_remain_supported(kind):
    result = evaluate_full_control_action(
        {"kind": kind, "scope": "external"}, enabled=True, task_active=True
    )
    assert result["decision"] == "allow"


def test_full_control_requires_user_enabled_mode():
    result = evaluate_full_control_action(
        {"kind": "read", "scope": "local"}, enabled=False, task_active=True
    )
    assert result["decision"] == "deny"


def test_full_control_requires_an_active_user_task():
    result = evaluate_full_control_action(
        {"kind": "read", "scope": "local"}, enabled=True, task_active=False
    )
    assert result["decision"] == "deny"


def test_emergency_stop_blocks_even_routine_actions():
    result = evaluate_full_control_action(
        {"kind": "read", "scope": "local"}, enabled=True, task_active=True, emergency_stopped=True
    )
    assert result["decision"] == "deny"


def test_unknown_task_actions_are_denied_until_explicitly_reviewed():
    result = evaluate_full_control_action(
        {"kind": "future_tool_action", "scope": "local"}, enabled=True, task_active=True
    )
    assert result["decision"] == "deny"
    for kind in ("execute_arbitrary_code", "disable_security"):
        result = evaluate_full_control_action(
            {"kind": kind, "scope": "local"}, enabled=True, task_active=True, approved=True
        )
        assert result["decision"] == "deny"
