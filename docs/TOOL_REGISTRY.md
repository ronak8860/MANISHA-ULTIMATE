# Built-in Tool Registry Contract

MANISHA's tool registry is an in-process catalogue for trusted application-defined handlers.

Each tool declares:
- A stable lowercase identifier and human-readable description.
- A strict object input schema with required fields and no additional properties.
- A permission action (`kind`, `scope`, and optional reversibility/consequence metadata).
- A Python handler that receives a validated copy of the payload.

## Execution contract
1. Resolve the tool by exact registered name.
2. Validate payload shape, required fields, allowed fields, JSON-like primitive types and optional enums.
3. Evaluate the action against the autonomy policy.
4. Return `denied` or `approval_required` without invoking the handler when policy does not allow execution.
5. Invoke the registered handler only after validation and permission approval.

## Security boundaries
- Tool handlers are registered by trusted application code; this module does not import or execute downloaded skills.
- No arbitrary shell, Python, PowerShell or dynamic module execution is provided.
- External writes and consequential actions inherit the permission gate's explicit approval requirement.
- Tool descriptions expose metadata only, never handler objects or credentials.

## Full Control behavior
When Full Control is enabled and a user-authorized task is active, registered ordinary local and external task actions may proceed without repeated approvals. Payment, password/credential operations, arbitrary code execution and disabling security controls are denied centrally. Emergency Stop and active-task checks remain mandatory. Desktop tools may compose task-relevant text and select public HTTP(S) destinations from the task context; password-field detection, screen bounds, unique visible UI Automation targets and task scope remain enforced.

## Current limitation
The registry is a core API foundation. Not every operating-system action or external integration has a registered, tested adapter, and no claim is made that all 60 specialist departments are implemented.
