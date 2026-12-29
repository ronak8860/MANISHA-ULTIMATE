# Mission Control State Machine

Mission records are stored in SQLite with a durable plan payload, status, progress percentage, detail, and UTC timestamps. Existing databases are upgraded in place by adding the progress column and event table without dropping mission rows.

## States
- `QUEUED`: created, not yet planned.
- `PLANNED`: plan is ready for execution review.
- `AWAITING_APPROVAL`: a gated action needs explicit user approval.
- `RUNNING`: an approved mission is executing.
- `BLOCKED`: execution cannot proceed until a dependency or user input is available.
- `FAILED`: execution ended with an error; retry requires returning to `PLANNED`.
- `COMPLETED`: terminal success state; progress is finalized at 100%.
- `CANCELLED`: terminal cancellation state.

## Progress and activity history
- `update_progress(mission_id, percentage, detail=None)` accepts integer percentages from 0 to 100 only while a mission is RUNNING.
- Mission creation, status transitions and progress updates append activity events in the same SQLite transaction as the state change.
- `list_events(mission_id, limit=100)` returns chronological history, bounded to 1–500 events.
- Progress and event history survive application restarts. Event records are append-only through this service; no event-edit or delete API is exposed.

## Safety and consistency
- Transitions are validated against an explicit state graph.
- SQLite `BEGIN IMMEDIATE` protects transition checks and updates from concurrent stale writes.
- Callers may supply `expected_status` to reject stale UI/agent updates.
- Mission and event list queries are bounded to at most 500 records.
- This module stores and validates mission state; it does not itself execute tools or bypass the tool permission registry. Malformed target-state values are rejected with a controlled validation error.

## Current limitation
The state machine is implemented as a core service. The existing Tkinter Mission Control screen has not yet been migrated to display or control these mission records, and no planner currently drives progress updates automatically.
