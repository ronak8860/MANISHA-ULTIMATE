"""Policy gate for MANISHA tool execution.

The policy is intentionally deny-by-default. Tool adapters must call this
before performing side effects; UI approval is a separate, explicit step.
"""

VALID_LEVELS = {0, 1, 2, 3, 4}
ALWAYS_DENIED_KINDS = {"execute_arbitrary_code", "disable_security"}
_ALLOWED_ACTION_FIELDS = {"kind", "scope", "reversible", "consequential"}
_VALID_KINDS = {"read", "launch_app", "write", "cancel", "scheduled"}


def evaluate_permission(action, autonomy_level=1, approved=False):
    """Return an auditable allow/deny/approval_required decision.

    Action fields:
      kind: read | launch_app | write | cancel | scheduled
      scope: local | external
      reversible: boolean indicating reliable rollback for local writes
      consequential: boolean indicating material impact
    """
    if not isinstance(action, dict):
        return _decision("deny", "Action description must be an object.")
    if isinstance(autonomy_level, bool) or not isinstance(autonomy_level, int) or autonomy_level not in VALID_LEVELS:
        return _decision("deny", "Autonomy level must be an integer from 0 to 4.")
    if not isinstance(approved, bool):
        return _decision("deny", "Approval must be an explicit boolean value.")
    if set(action) - _ALLOWED_ACTION_FIELDS:
        return _decision("deny", "Action description contains unsupported fields.")

    kind = action.get("kind")
    scope = action.get("scope", "local")
    reversible = action.get("reversible", False)
    consequential = action.get("consequential", False)

    if not isinstance(kind, str) or kind not in _VALID_KINDS | ALWAYS_DENIED_KINDS:
        return _decision("deny", "Unknown or invalid action type.")
    if not isinstance(scope, str) or scope not in {"local", "external"}:
        return _decision("deny", "Unknown action scope.")
    if not isinstance(reversible, bool) or not isinstance(consequential, bool):
        return _decision("deny", "Action policy flags must be explicit boolean values.")

    if kind in ALWAYS_DENIED_KINDS:
        return _decision("deny", "This action is prohibited by MANISHA's safety policy.")
    if autonomy_level == 0:
        return _decision("deny", "Autonomy level 0 is advice-only.")

    if kind in {"read", "launch_app"}:
        required_level = 1
    elif kind == "write" and scope == "local" and reversible:
        required_level = 2
    elif kind == "cancel" and scope == "local":
        required_level = 2
    elif kind == "write" and scope == "external":
        required_level = 3
    elif kind == "scheduled":
        required_level = 4
    else:
        return _decision("deny", "Action type or reversibility is not permitted.")

    if autonomy_level < required_level:
        return _decision("deny", f"This action requires autonomy level {required_level}.")

    requires_approval = kind == "scheduled" or scope == "external" or consequential
    if requires_approval and not approved:
        return _decision("approval_required", "Explicit user approval is required.")

    return _decision("allow", "Action is permitted by the configured autonomy level.")


def _decision(status, reason):
    return {"decision": status, "reason": reason}
