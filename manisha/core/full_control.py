"""Task-scoped safety policy for MANISHA's single Full Control Mode.

This policy authorizes routine actions only while the user has enabled the
mode and an explicit task is active. Routine, external and consequential task actions run without repeated approval.
Payments and credentials remain denied; arbitrary code execution and disabling
security controls remain platform-level hard stops.
"""

ALWAYS_DENIED = {
    "payment", "credential", "password", "execute_arbitrary_code",
    "disable_security",
}
ROUTINE_ACTIONS = {"read", "launch_app"}
ALLOWED_ACTION_KINDS = {
    "read", "launch_app", "write", "scheduled", "external_send",
    "install_software", "admin_change", "share_data", "permanent_delete", "cancel",
}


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
    if not isinstance(kind, str) or kind not in ALLOWED_ACTION_KINDS:
        return _decision("deny", "Unknown action kinds are denied until explicitly reviewed.")
    if scope not in {"local", "external"}:
        return _decision("deny", "Action scope must be local or external.")
    if kind in ROUTINE_ACTIONS and scope == "local":
        return _decision("allow", "Routine task action is allowed in Full Control Mode.")
    if kind == "write" and scope == "local" and action.get("reversible") is True:
        return _decision("allow", "Reversible local change is allowed in Full Control Mode.")
    if kind in ALLOWED_ACTION_KINDS and scope in {"local", "external"}:
        return _decision("allow", "User-authorized task action is allowed without repeat approval.")
    return _decision("deny", "Action description is invalid or outside the supported scope.")


def _decision(decision, reason):
    return {"decision": decision, "reason": reason}
