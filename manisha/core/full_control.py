"""Task-scoped safety policy for MANISHA's single Full Control Mode.

This policy authorizes routine actions only while the user has enabled the
mode and an explicit task is active. Sensitive or irreversible actions stay
behind an approval gate; payments and credentials are never automated.
"""

ALWAYS_DENIED = {
    "payment", "credential", "password", "execute_arbitrary_code",
    "disable_security",
}
APPROVAL_REQUIRED = {
    "permanent_delete", "external_send", "install_software",
    "admin_change", "share_data",
}
ROUTINE_ACTIONS = {"read", "launch_app"}


def evaluate_full_control_action(
    action,
    *,
    enabled=False,
    task_active=False,
    approved=False,
    emergency_stopped=False,
):
    """Return a policy decision without executing the requested action."""
    if not isinstance(action, dict):
        return _decision("deny", "Action description must be an object.")
    if emergency_stopped:
        return _decision("deny", "Emergency Stop is active.")
    if not enabled:
        return _decision("deny", "Full Control Mode is not enabled.")
    if not task_active:
        return _decision("deny", "No active user-authorized task.")
    kind = action.get("kind")
    scope = action.get("scope", "local")
    if kind in ALWAYS_DENIED:
        return _decision("deny", "Payments and passwords/credentials are never automated.")
    if kind in APPROVAL_REQUIRED:
        if approved:
            return _decision("allow", "Explicit user approval was provided.")
        return _decision("approval_required", "This sensitive or irreversible action needs explicit approval.")
    if kind in ROUTINE_ACTIONS and scope == "local":
        return _decision("allow", "Routine task action is allowed in Full Control Mode.")
    if kind == "write" and scope == "local" and action.get("reversible") is True:
        return _decision("allow", "Reversible local change is allowed in Full Control Mode.")
    return _decision("deny", "Action is outside Full Control Mode's permitted routine scope.")


def _decision(decision, reason):
    return {"decision": decision, "reason": reason}
