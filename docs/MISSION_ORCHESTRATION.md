# MANISHA Mission Orchestration

## Specialist registry
- Specialists are registered by trusted application code with a fixed set of capability identifiers.
- A mission plan can select only a registered specialist and one of that specialist's registered capabilities.
- Plans contain structured JSON inputs only. Shell commands, Python source, module paths, dynamic imports and arbitrary executable payloads are rejected.
- A specialist handler receives only its capability name and a copy of the step input. It must use the existing application tool/permission boundaries for side effects.

## Mission runner
- Plans contain 1–100 sequential steps with unique IDs, titles, specialist names, capability names and optional object inputs. Each step input is JSON-only, at most 16 KB and limited to eight nested levels; the mission creation tool validates the full plan before persisting it.
- Each step's status, attempt count, result or bounded error is persisted in SQLite.
- Progress is updated automatically after successful steps; completion sets 100%.
- A failed step blocks the mission and is recorded in activity history. Rerunning retries the failed step and does not repeat completed steps.
- A stop callback pauses before the next step. The runner does not silently resume a paused mission.
- This is a deterministic orchestration foundation, not yet autonomous LLM-to-LLM delegation. No specialist cloud agents are created automatically; app code must register concrete handlers.

## Safety boundaries
- No arbitrary code, shell, credentials, payments or external system writes are introduced by the orchestrator.
- Existing registered tool permission checks remain authoritative for any handler that invokes a tool.
- Specialist result fields named like credentials, authorization headers, cookies, sessions, tokens or secrets are redacted before persistence. Result payloads remain size-limited.
- Real external connectors and production warehouse mutations remain out of scope until individually integrated and tested.


## Recovery and explicit retry controls
- A stale RUNNING mission can be recovered only through the explicit recovery action, with the exact mission ID named in the original user request. Recovery pauses the mission and marks only in-flight steps INTERRUPTED; it never replays work.
- An interrupted step can be reset for retry only while its mission is PAUSED. The retry action requires the original user request to explicitly name both the exact mission ID and exact step ID, and to request retry/rerun/repeat.
- Identifier matching uses complete tokens so a number or step name embedded inside a larger identifier does not count as authorization.
- Mission execution checks both Emergency Stop and task-session revocation at each step boundary. If the session is inactive before a step starts, that step remains PENDING rather than being incorrectly marked as an uncertain in-flight action.

## Dependency-aware planning
- Each step may include an optional `depends_on` array of step IDs. Dependencies must be unique and refer only to earlier steps, which makes the plan acyclic and deterministic.
- Dependency metadata is persisted with each step run and compared on resume; changing a dependency after execution history exists is rejected.
- A step is dispatched only after every declared prerequisite is COMPLETED. A missing prerequisite blocks the mission rather than allowing dependent work to run.
- The runner remains sequential in this release. Explicit dependencies are the foundation for future safe scheduling; they do not imply that side-effecting actions run concurrently.
- Memory retrieval tokenizes Unicode text (including Hindi), ranks exact phrase matches and confidence, filters expired entries, and bounds retrieval to the newest 10,000 global/MANISHA records.


## Stop-guard failure behavior
- The runner rejects a non-callable stop guard before it changes mission state or creates persisted step-run rows.
- Stop checks run at step boundaries. If the stop-check callback raises or its result cannot be evaluated, the runner fails closed and pauses rather than treating the failure as permission to continue.
- If the stop check fails after a step has completed, its result remains persisted as COMPLETED and the mission pauses before dispatching another step. The completed action is not replayed.
- Stop-guard exception details are withheld from mission history and user-facing results.


## Worker lifecycle and recovery fencing

- Each MissionRunner instance receives a unique worker identifier. Atomic mission claims persist that identifier plus UTC start and heartbeat timestamps.
- The runner refreshes its heartbeat at safe step boundaries and after a specialist returns. A long-running specialist call can therefore appear stale while it is still executing; stale classification is diagnostic, not proof of process death.
- `mission.worker_status` is read-only and reports worker identity, heartbeat age and stale state. It never changes mission status or triggers recovery.
- Heartbeat refresh, step start/finish/interruption, progress writes and runner status transitions are checked against the current worker identity inside their SQLite write transactions. A stale runner cannot overwrite a replacement worker's step or mission state.
- Runner-triggered crash quarantine also checks worker ownership in its recovery transaction; explicit user recovery remains a separate action.
- Unexpected runner failures attempt quarantine only when the same worker still owns the mission, with ownership checked inside the recovery transaction. An older runner cannot use its exception handler to pause a newer worker's claim.
- Explicit recovery still marks uncertain in-flight steps INTERRUPTED and requires user review before retry. No stale lease takeover, automatic replay or background heartbeat thread is enabled.
