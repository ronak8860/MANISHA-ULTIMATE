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
