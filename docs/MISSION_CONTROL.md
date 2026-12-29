# Mission Control State Machine

Mission records are stored in SQLite with a durable plan payload, status, detail, and UTC timestamps.

## States
- `QUEUED`: created, not yet planned.
- `PLANNED`: plan is ready for execution review.
- `AWAITING_APPROVAL`: a gated action needs explicit user approval.
- `RUNNING`: an approved mission is executing.
- `BLOCKED`: execution cannot proceed until a dependency or user input is available.
- `FAILED`: execution ended with an error; retry requires returning to `PLANNED`.
- `COMPLETED`: terminal success state.
- `CANCELLED`: terminal cancellation state.

## Safety and consistency
- Transitions are validated against an explicit state graph.
- SQLite `BEGIN IMMEDIATE` protects transition checks and updates from concurrent stale writes.
- Callers may supply `expected_status` to reject stale UI/agent updates.
- Mission list queries are bounded to at most 500 records.
- This module stores and validates mission state; it does not itself execute tools or bypass the tool permission registry. Malformed target-state values are rejected with a controlled validation error.

## Current limitation
The state machine is implemented as a core service. The existing Tkinter Mission Control screen has not yet been migrated to display or control these new mission records.
