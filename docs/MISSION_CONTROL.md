# Mission Control State Machine

Mission records are stored in SQLite with a durable plan payload, status, progress percentage, detail, and UTC timestamps. Existing databases are upgraded in place by adding the progress column and event table without dropping mission rows.

## States
- `QUEUED`: created, not yet planned.
- `PLANNED`: plan is ready for execution review.
- `AWAITING_APPROVAL`: a gated action needs explicit user approval.
- `RUNNING`: an approved mission is executing.
- `PAUSED`: a user-paused mission; progress updates remain disabled until it resumes.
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
- Step completion is accepted only for a step currently marked RUNNING; stale or duplicate finish calls cannot overwrite a completed result.
- This module stores and validates mission state; it does not itself execute tools or bypass the tool permission registry. Malformed target-state values are rejected with a controlled validation error.

## Desktop Mission Control UI
The Tkinter Mission Control page includes separate Task Queue and Mission Tracker tabs. The tracker creates and lists missions, displays status and progress, shows chronological activity history plus persisted execution-step status, attempt counts and bounded errors, and exposes validated actions to plan, start/resume, pause, request approval, block, complete or cancel a mission. A progress slider and optional step note save progress only while a mission is RUNNING. Invalid transitions are shown without mutating the mission.

## Current limitation
The UI remains a local mission tracker and does not yet start arbitrary saved plans directly from the desktop page. AI Chat can create and run bounded missions through the registered tool layer; step results are visible in Mission Tracker. Independent LLM-to-LLM delegation and planner-driven planning remain unimplemented.
