"""Bounded specialist dispatch and resumable, step-by-step mission execution.

Specialists are trusted in-process handlers registered by application code. Plans
cannot provide Python, shell commands, module paths or executable source.
"""
from dataclasses import dataclass
import json
import math
import re
import time
import uuid
from manisha.core.task_session import TaskCancelledError
from manisha.core.tool_registry import ToolExecutionError


class SpecialistError(ValueError):
    """Raised when a specialist or capability is not registered."""


class MissionPlanError(ValueError):
    """Raised when a mission plan is malformed or exceeds safety limits."""


@dataclass(frozen=True)
class Specialist:
    name: str
    capabilities: frozenset
    handler: object


_SECRET_VALUE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret|"
    r"authorization|cookie|session|credential|private[_-]?key)\b"
    r"(\s*[:=]\s*)([^\s,;]+)"
)
_BEARER_VALUE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_MAX_RESULT_CHARS = 16_000
_MAX_STEP_INPUT_BYTES = 16 * 1024
_MAX_STEP_INPUT_DEPTH = 8


def _request_has_exact_identifier(user_request, identifier):
    """Match an identifier as a complete token, not a numeric/alphanumeric substring."""
    if not isinstance(user_request, str) or not user_request.strip():
        return False
    token = re.escape(str(identifier))
    return bool(re.search(
        rf"(?<![A-Za-z0-9_-]){token}(?![A-Za-z0-9_-])",
        user_request,
        re.IGNORECASE,
    ))


def _validate_json_input(value, depth=0):
    if depth > _MAX_STEP_INPUT_DEPTH:
        raise MissionPlanError("Mission step input nesting exceeds the safety limit.")
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        import math
        if not math.isfinite(value):
            raise MissionPlanError("Mission step input must contain finite JSON numbers.")
        return
    if isinstance(value, list):
        for item in value:
            _validate_json_input(item, depth + 1)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or len(key) > 128:
                raise MissionPlanError("Mission step input object keys must be short strings.")
            _validate_json_input(item, depth + 1)
        return
    raise MissionPlanError("Mission step input must contain JSON-compatible values.")


def _sanitize_result(value, depth=0):
    """Return JSON-safe, redacted and bounded specialist output."""
    if depth > 8:
        return "[maximum nesting reached]"
    if isinstance(value, str):
        value = _SECRET_VALUE.sub(r"\1\2[REDACTED]", value)
        value = _BEARER_VALUE.sub("Bearer [REDACTED]", value)
        return value[:4_000]
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        import math
        return value if math.isfinite(value) else "[non-finite number omitted]"
    if isinstance(value, dict):
        safe = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= 100:
                safe["_truncated"] = True
                break
            safe_key = str(key)[:128]
            if re.search(r"(?i)(api[_-]?key|token|password|secret|credential|authorization|cookie|session)", safe_key):
                safe[safe_key] = "[REDACTED]"
            else:
                safe[safe_key] = _sanitize_result(item, depth + 1)
        return safe
    if isinstance(value, (list, tuple)):
        safe = [_sanitize_result(item, depth + 1) for item in value[:100]]
        if len(value) > 100:
            safe.append("[additional items omitted]")
        return safe
    return str(value)[:4_000]


def _bounded_result(value):
    safe = _sanitize_result(value)
    try:
        encoded = json.dumps(safe, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        encoded = json.dumps(str(safe)[:4_000], ensure_ascii=False)
    if len(encoded) <= _MAX_RESULT_CHARS:
        return safe
    return {
        "truncated": True,
        "preview": encoded[:_MAX_RESULT_CHARS - 100],
        "notice": "Specialist result was shortened before it was stored.",
    }


class SpecialistRegistry:
    """Allowlisted specialist handlers with narrow capability boundaries."""
    def __init__(self):
        self._specialists = {}

    def register(self, name, capabilities, handler):
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{1,31}", name):
            raise ValueError("Specialist name must be a lowercase identifier.")
        if name in self._specialists:
            raise ValueError(f"Specialist {name!r} is already registered.")
        if not isinstance(capabilities, (set, frozenset, list, tuple)) or not capabilities:
            raise ValueError("At least one specialist capability is required.")
        try:
            allowed = frozenset(capabilities)
        except TypeError as exc:
            raise ValueError("Specialist capabilities must be hashable identifiers.") from exc
        if any(not isinstance(item, str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{1,63}", item)
               for item in allowed):
            raise ValueError("Specialist capabilities must be lowercase identifiers.")
        if not callable(handler):
            raise ValueError("Specialist handler must be callable.")
        self._specialists[name] = Specialist(name, allowed, handler)

    def describe(self):
        return [
            {"name": item.name, "capabilities": sorted(item.capabilities)}
            for item in sorted(self._specialists.values(), key=lambda specialist: specialist.name)
        ]

    def dispatch(self, specialist, capability, payload):
        if not isinstance(specialist, str) or not isinstance(capability, str):
            raise SpecialistError("Specialist and capability identifiers must be text.")
        item = self._specialists.get(specialist)
        if item is None:
            raise SpecialistError(f"Specialist {specialist!r} is not registered.")
        if capability not in item.capabilities:
            raise SpecialistError(f"Specialist {specialist!r} is not allowed to use {capability!r}.")
        if not isinstance(payload, dict):
            raise MissionPlanError("Specialist input must be an object.")
        import copy
        return item.handler(capability, copy.deepcopy(payload))


def validate_mission_plan(plan):
    """Validate a bounded dependency graph and return a stable topological order."""
    if not isinstance(plan, dict) or set(plan) != {"steps"}:
        raise MissionPlanError("Mission plan must contain only a steps array.")
    steps = plan["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
        raise MissionPlanError("Mission plan must contain between 1 and 100 steps.")

    normalized = []
    by_id = {}
    original_order = {}
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise MissionPlanError(f"Step {index + 1} must be an object.")
        required = {"id", "title", "specialist", "capability"}
        if not required.issubset(step) or set(step) - (required | {"input", "depends_on"}):
            raise MissionPlanError(f"Step {index + 1} has missing or unsupported fields.")
        step_id, title = step["id"], step["title"]
        specialist, capability = step["specialist"], step["capability"]
        payload = step.get("input", {})
        if not isinstance(step_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", step_id):
            raise MissionPlanError(f"Step {index + 1} has an invalid id.")
        if step_id in by_id:
            raise MissionPlanError(f"Duplicate step id: {step_id}.")
        dependencies = step.get("depends_on", [])
        if not isinstance(dependencies, list) or len(dependencies) > 99:
            raise MissionPlanError(f"Step {step_id} dependencies must be a list of at most 99 IDs.")
        if any(not isinstance(item, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", item)
               for item in dependencies):
            raise MissionPlanError(f"Step {step_id} dependencies must contain valid step IDs.")
        if len(set(dependencies)) != len(dependencies):
            raise MissionPlanError(f"Step {step_id} dependencies cannot contain duplicates.")
        if step_id in dependencies:
            raise MissionPlanError(f"Step {step_id} cannot depend on itself.")
        if not isinstance(title, str) or not title.strip() or len(title) > 200:
            raise MissionPlanError(f"Step {step_id} needs a title of 1–200 characters.")
        if not isinstance(specialist, str) or not isinstance(capability, str):
            raise MissionPlanError(f"Step {step_id} needs a specialist and capability.")
        if not isinstance(payload, dict):
            raise MissionPlanError(f"Step {step_id} input must be an object.")
        _validate_json_input(payload)
        try:
            encoded_payload = json.dumps(
                payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            )
        except (TypeError, ValueError) as exc:
            raise MissionPlanError("Mission step input must be valid JSON.") from exc
        if len(encoded_payload.encode("utf-8")) > _MAX_STEP_INPUT_BYTES:
            raise MissionPlanError("Mission step input exceeds the 16 KB safety limit.")
        item = {"id": step_id, "title": title.strip(), "specialist": specialist,
                "capability": capability, "input": payload,
                "depends_on": list(dependencies)}
        by_id[step_id] = item
        original_order[step_id] = index
        normalized.append(item)

    for item in normalized:
        missing = [dependency for dependency in item["depends_on"] if dependency not in by_id]
        if missing:
            raise MissionPlanError(
                f"Step {item['id']} references unknown dependencies: {', '.join(missing)}."
            )
        forward = [
            dependency for dependency in item["depends_on"]
            if original_order[dependency] >= original_order[item["id"]]
        ]
        if forward:
            raise MissionPlanError(
                f"Step {item['id']} dependencies must refer to earlier steps: "
                + ", ".join(forward) + "."
            )
    # Kahn's algorithm with original-position tie-breaking keeps execution deterministic.
    indegree = {item["id"]: len(item["depends_on"]) for item in normalized}
    dependents = {item["id"]: [] for item in normalized}
    for item in normalized:
        for dependency in item["depends_on"]:
            dependents[dependency].append(item["id"])
    ready = sorted(
        (step_id for step_id, degree in indegree.items() if degree == 0),
        key=original_order.__getitem__,
    )
    ordered = []
    while ready:
        step_id = ready.pop(0)
        ordered.append(by_id[step_id])
        for dependent in dependents[step_id]:
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                ready.append(dependent)
                ready.sort(key=original_order.__getitem__)
    if len(ordered) != len(normalized):
        cyclic = [step_id for step_id, degree in indegree.items() if degree > 0]
        raise MissionPlanError(
            "Mission plan contains a dependency cycle involving: "
            + ", ".join(sorted(cyclic, key=original_order.__getitem__)) + "."
        )
    return ordered


class MissionRunner:
    """Execute a saved mission plan sequentially and persist every step outcome."""
    def __init__(self, mission_store, specialists):
        self.store = mission_store
        self.specialists = specialists
        self.worker_id = uuid.uuid4().hex

    def run(self, mission_id, should_stop=None, *, max_steps=20, max_duration_seconds=60):
        if isinstance(max_steps, bool) or not isinstance(max_steps, int) or not 1 <= max_steps <= 100:
            raise MissionPlanError("max_steps must be an integer from 1 to 100.")
        if (isinstance(max_duration_seconds, bool)
                or not isinstance(max_duration_seconds, int)
                or not 1 <= max_duration_seconds <= 300):
            raise MissionPlanError("max_duration_seconds must be an integer from 1 to 300.")
        if should_stop is not None and not callable(should_stop):
            raise MissionPlanError("Mission stop guard must be callable.")
        stop_guard = should_stop if should_stop is not None else (lambda: False)

        def stop_requested():
            try:
                return bool(stop_guard()), False
            except Exception:
                # A failed safety check must never be interpreted as permission to continue.
                return True, True

        mission = self.store.get(mission_id)
        if mission["status"] == "RUNNING":
            return {
                "status": "ALREADY_RUNNING",
                "reason": "This mission is already running or needs explicit crash recovery; it was not started twice.",
                "mission": mission,
            }
        if mission["status"] == "COMPLETED":
            return {"status": "COMPLETED", "mission": mission}
        if mission["status"] == "QUEUED" and not self.store.is_due(mission_id):
            return {
                "status": "SCHEDULED",
                "scheduled_at": mission.get("scheduled_at"),
                "reason": "Mission is queued for a future time and was not started early.",
                "mission": mission,
            }
        steps = validate_mission_plan(mission["plan"])
        self.store.initialize_step_runs(mission_id, steps)
        interrupted = [
            item["step_id"] for item in self.store.list_step_runs(mission_id)
            if item["status"] == "INTERRUPTED"
        ]
        if interrupted:
            return {
                "status": "PAUSED", "interrupted_steps": interrupted,
                "reason": "An interrupted step has an uncertain outcome. Review it and explicitly request retry before continuing.",
                "mission": self.store.get(mission_id),
            }
        if not self.store.claim_for_run(mission_id, worker_id=self.worker_id):
            current = self.store.get(mission_id)
            if current["status"] == "QUEUED" and not self.store.is_due(mission_id):
                return {
                    "status": "SCHEDULED",
                    "scheduled_at": current.get("scheduled_at"),
                    "reason": "Mission is queued for a future time and was not started early.",
                    "mission": current,
                }
            if current["status"] == "PAUSED":
                return {
                    "status": "PAUSED",
                    "reason": "Mission could not be claimed because recovery review is still required.",
                    "mission": current,
                }
            return {
                "status": "ALREADY_RUNNING",
                "reason": "Another runner claimed this mission, or it is no longer eligible; no duplicate work was dispatched.",
                "mission": current,
            }
        total = len(steps)
        executed_steps = 0
        deadline = time.monotonic() + float(max_duration_seconds)
        try:
            for step in steps:
                if self.store.is_cancel_requested(mission_id):
                    mission = self.store.finalize_cancellation(mission_id)
                    return {"status": "CANCELLED", "mission": mission}
                stop, guard_failed = stop_requested()
                if stop:
                    reason = (
                        "Execution paused because the stop status could not be verified."
                        if guard_failed else "Execution paused by user."
                    )
                    self.store.transition(
                        mission_id, "PAUSED", reason=reason,
                        expected_worker_id=self.worker_id,
                    )
                    return {"status": "PAUSED", "mission": self.store.get(mission_id)}
                saved = {item["step_id"]: item for item in self.store.list_step_runs(mission_id)}
                if saved[step["id"]]["status"] == "COMPLETED":
                    continue
                unmet = [
                    dependency for dependency in step.get("depends_on", [])
                    if saved.get(dependency, {}).get("status") != "COMPLETED"
                ]
                if unmet:
                    self.store.transition(
                        mission_id, "BLOCKED",
                        reason=f"Step {step['id']} is waiting for completed dependencies.",
                        expected_worker_id=self.worker_id,
                    )
                    return {
                        "status": "BLOCKED", "blocked_step": step["id"],
                        "unmet_dependencies": unmet, "mission": self.store.get(mission_id),
                    }
                if executed_steps >= max_steps:
                    reason = (
                        f"Execution paused after the per-run limit of {max_steps} steps."
                    )
                    self.store.transition(
                        mission_id, "PAUSED", reason=reason,
                        expected_worker_id=self.worker_id,
                    )
                    return {
                        "status": "PAUSED", "budget_exhausted": "max_steps",
                        "executed_steps": executed_steps,
                        "reason": reason, "mission": self.store.get(mission_id),
                    }
                if time.monotonic() >= deadline:
                    reason = (
                        "Execution paused after reaching the per-run time budget."
                    )
                    self.store.transition(
                        mission_id, "PAUSED", reason=reason,
                        expected_worker_id=self.worker_id,
                    )
                    return {
                        "status": "PAUSED", "budget_exhausted": "max_duration_seconds",
                        "executed_steps": executed_steps,
                        "reason": reason, "mission": self.store.get(mission_id),
                    }
                self.store.heartbeat(mission_id, self.worker_id)
                started_attempt = self.store.record_step_started(
                    mission_id, step["id"], worker_id=self.worker_id
                )
                if started_attempt is None:
                    mission = self.store.finalize_cancellation(mission_id)
                    return {"status": "CANCELLED", "mission": mission}
                executed_steps += 1
                try:
                    result = self.specialists.dispatch(
                        step["specialist"], step["capability"], step["input"]
                    )
                except TaskCancelledError:
                    self.store.record_step_interrupted(
                        mission_id, step["id"], worker_id=self.worker_id
                    )
                    if self.store.is_cancel_requested(mission_id):
                        mission = self.store.finalize_cancellation(
                            mission_id,
                            reason="Mission cancelled after the active step was interrupted.",
                        )
                        return {
                            "status": "CANCELLED", "interrupted_step": step["id"],
                            "reason": "Mission cancelled; the interrupted step remains marked for outcome review.",
                            "mission": mission,
                        }
                    self.store.transition(
                        mission_id, "PAUSED",
                        reason=f"Step {step['id']} was interrupted; review its outcome before retrying.",
                        expected_worker_id=self.worker_id,
                    )
                    return {
                        "status": "PAUSED", "interrupted_step": step["id"],
                        "reason": "The step may have partially completed. Review its outcome and explicitly retry if appropriate.",
                        "mission": self.store.get(mission_id),
                    }
                except Exception:
                    safe_error = "Step execution failed; details were withheld."
                    self.store.record_step_finished(
                        mission_id, step["id"], error=safe_error,
                        worker_id=self.worker_id,
                    )
                    if self.store.is_cancel_requested(mission_id):
                        mission = self.store.finalize_cancellation(
                            mission_id,
                            reason="Mission cancelled after the active step failed.",
                        )
                        return {
                            "status": "CANCELLED", "failed_step": step["id"],
                            "error": safe_error, "mission": mission,
                        }
                    self.store.transition(
                        mission_id, "BLOCKED",
                        reason=f"Step {step['id']} failed; retry after resolving the issue.",
                        expected_worker_id=self.worker_id,
                    )
                    return {"status": "BLOCKED", "failed_step": step["id"],
                            "error": safe_error, "mission": self.store.get(mission_id)}
                else:
                    self.store.heartbeat(mission_id, self.worker_id)
                    safe_result = _bounded_result(result)
                    if safe_result is None:
                        safe_result = {"value": None}
                    self.store.record_step_finished(
                        mission_id, step["id"], result=safe_result,
                        worker_id=self.worker_id,
                    )
                completed = sum(item["status"] == "COMPLETED"
                                for item in self.store.list_step_runs(mission_id))
                self.store.update_progress(
                    mission_id, int(completed * 100 / total),
                    detail=f"Completed {completed} of {total} mission steps.",
                    worker_id=self.worker_id,
                )
                if self.store.is_cancel_requested(mission_id):
                    mission = self.store.finalize_cancellation(mission_id)
                    return {"status": "CANCELLED", "mission": mission}
                stop, guard_failed = stop_requested()
                if stop:
                    reason = (
                        "Execution paused after the current step because the stop status "
                        "could not be verified."
                        if guard_failed else "Execution paused after the current step."
                    )
                    self.store.transition(
                        mission_id, "PAUSED", reason=reason,
                        expected_worker_id=self.worker_id,
                    )
                    return {"status": "PAUSED", "mission": self.store.get(mission_id)}
                if time.monotonic() >= deadline and executed_steps < total:
                    reason = "Execution paused after reaching the per-run time budget."
                    self.store.transition(
                        mission_id, "PAUSED", reason=reason,
                        expected_worker_id=self.worker_id,
                    )
                    return {
                        "status": "PAUSED", "budget_exhausted": "max_duration_seconds",
                        "executed_steps": executed_steps,
                        "reason": reason, "mission": self.store.get(mission_id),
                    }
            mission = self.store.transition(
                mission_id, "COMPLETED", reason="All mission steps completed.",
                expected_worker_id=self.worker_id,
            )
            return {"status": mission["status"], "mission": mission}
        except Exception:
            # An unexpected runner/persistence error may happen after a specialist
            # performed an external side effect but before its outcome was saved.
            # Quarantine every still-RUNNING step and pause the mission; never make
            # an uncertain step eligible for an automatic retry.
            try:
                current = self.store.get(mission_id)["status"]
                if current == "RUNNING":
                    self.store.recover_running_mission(
                        mission_id, expected_worker_id=self.worker_id
                    )
            except Exception:
                # Preserve the original failure. If storage itself is unavailable,
                # leave the RUNNING marker intact so explicit recovery can be retried.
                pass
            raise

    def recover_interrupted_mission(self, mission_id):
        """Explicitly recover a stale RUNNING mission without replaying its steps."""
        return self.store.recover_running_mission(mission_id)

    def retry_interrupted_step(self, mission_id, step_id):
        """Reset exactly one interrupted step after an explicit user-authorized retry."""
        return self.store.reset_interrupted_step(mission_id, step_id)


class MissionScheduler:
    """Process a bounded batch of queued missions whose scheduled time has arrived.

    The host application must invoke run_due periodically; this class deliberately
    does not create an unmanaged background thread or bypass application lifecycle.
    """

    def __init__(self, mission_store, runner):
        self.store = mission_store
        self.runner = runner

    def run_due(self, *, limit=10, should_stop=None):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
            raise ValueError("Mission scheduler batch limit must be between 1 and 20.")
        if should_stop is not None and not callable(should_stop):
            raise ValueError("Mission scheduler stop guard must be callable.")
        stop_guard = should_stop if should_stop is not None else (lambda: False)

        def check_stop():
            try:
                return bool(stop_guard()), None
            except Exception:
                # Never include exception text from a failed safety guard in output.
                return True, "stop_guard_error"

        stopped, stop_reason = check_stop()
        if stopped:
            return {
                "status": "PAUSED", "processed": 0, "results": [],
                "outcome_counts": {}, "completed": 0, "failed": 0,
                "stop_reason": stop_reason or "stop_requested",
            }

        due = self.store.list_due_missions(limit=limit)
        results = []
        for mission in due:
            stopped, reason = check_stop()
            if stopped:
                stop_reason = reason or "stop_requested"
                break
            try:
                result = self.runner.run(mission["id"], should_stop=stop_guard)
                result_status = result.get("status", "UNKNOWN")
            except Exception:
                # A malformed mission must not prevent other due missions from running.
                result_status = "ERROR"
            results.append({
                "mission_id": mission["id"],
                "status": result_status,
            })

        outcome_counts = {}
        for item in results:
            outcome_counts[item["status"]] = outcome_counts.get(item["status"], 0) + 1
        completed = outcome_counts.get("COMPLETED", 0)
        failed = sum(outcome_counts.get(state, 0) for state in ("ERROR", "FAILED", "BLOCKED"))
        if not results and not due and stop_reason is None:
            status = "IDLE"
        elif stop_reason is not None or len(results) < len(due):
            status = "PAUSED"
        elif all(item["status"] == "COMPLETED" for item in results):
            status = "COMPLETED"
        else:
            status = "PARTIAL"
        return {
            "status": status,
            "processed": len(results),
            "results": results,
            "outcome_counts": dict(sorted(outcome_counts.items())),
            "completed": completed,
            "failed": failed,
            "stop_reason": stop_reason,
        }


def register_mission_tools(tool_registry, mission_store, permission_context=None, user_request=""):
    """Expose mission planning/execution through the existing guarded tool registry."""
    permission_context = permission_context or (lambda: {})
    capabilities_by_specialist = {}
    for spec in tool_registry.describe():
        prefix = spec["name"].split(".", 1)[0]
        if prefix == "mission" or "." not in spec["name"]:
            continue
        capabilities_by_specialist.setdefault(prefix, set()).add(spec["name"])
    specialists = SpecialistRegistry()
    for specialist, capabilities in capabilities_by_specialist.items():
        def dispatch(capability, payload, registry=tool_registry):
            context = dict(permission_context() or {})
            context.setdefault("autonomy_level", 1)
            if context.get("emergency_stopped") is True or (
                "task_active" in context and context["task_active"] is False
            ):
                raise TaskCancelledError("emergency_stop")
            result = registry.call(capability, payload, **context)
            if result.get("status") != "success":
                raise RuntimeError(result.get("reason") or "Tool was not permitted.")
            return result.get("result")
        specialists.register(specialist, capabilities, dispatch)
    runner = MissionRunner(mission_store, specialists)
    def create_mission(payload):
        if not isinstance(payload["title"], str) or not payload["title"].strip() or len(payload["title"]) > 200:
            raise MissionPlanError("Mission title must contain 1–200 characters.")
        normalized = validate_mission_plan(payload["plan"])
        mission_id = mission_store.create(
            payload["title"], plan={"steps": normalized},
            scheduled_at=payload.get("scheduled_at"),
        )
        return {"mission_id": mission_id}

    tool_registry.register(
        name="mission.create", description="Create a validated, bounded persistent multi-step mission plan.",
        input_schema={"type": "object", "properties": {
            "title": {"type": "string"}, "plan": {"type": "object"},
            "scheduled_at": {"type": "string"},
        }, "required": ["title", "plan"], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=create_mission,
    )
    tool_registry.register(
        name="mission.list_due",
        description="List queued missions that are due now; does not start or execute them.",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        action={"kind": "read", "scope": "local", "reversible": True},
        handler=lambda payload: {
            "missions": [
                {
                    "id": item["id"],
                    "title": item["title"],
                    "status": item["status"],
                    "scheduled_at": item.get("scheduled_at"),
                    "progress": item["progress"],
                    "created_at": item["created_at"],
                    "updated_at": item["updated_at"],
                }
                for item in mission_store.list_due_missions(limit=100)
            ]
        },
    )

    def run_due_missions(payload):
        def scheduler_should_stop():
            context = dict(permission_context() or {})
            return (
                context.get("emergency_stopped") is True
                or context.get("task_active") is False
            )
        scheduler = MissionScheduler(mission_store, runner)
        return scheduler.run_due(
            limit=payload.get("limit", 10),
            should_stop=scheduler_should_stop,
        )

    tool_registry.register(
        name="mission.run_due",
        description="Process up to 20 queued missions whose scheduled time has arrived, using the normal permission and Emergency Stop checks. This is a bounded scheduler tick, not a persistent background service.",
        input_schema={"type": "object", "properties": {
            "limit": {"type": "integer"},
        }, "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=run_due_missions,
    )

    def mission_overview(payload):
        try:
            return mission_store.get_overview(limit=payload.get("limit", 20))
        except ValueError as exc:
            raise ToolExecutionError("Mission overview request is outside the supported limits.") from exc

    tool_registry.register(
        name="mission.overview",
        description="Read Mission Control dashboard counts, due queue size and bounded recent mission metadata; excludes plans and execution payloads.",
        input_schema={"type": "object", "properties": {
            "limit": {"type": "integer"},
        }, "additionalProperties": False},
        action={"kind": "read", "scope": "local", "reversible": True},
        handler=mission_overview,
    )

    def mission_ready_steps(payload):
        return mission_store.get_ready_steps(payload["mission_id"])

    tool_registry.register(
        name="mission.ready_steps",
        description="Read dependency-ready specialist work and waiting/running step IDs without exposing inputs, results or dispatching any work.",
        input_schema={"type": "object", "properties": {
            "mission_id": {"type": "integer"},
        }, "required": ["mission_id"], "additionalProperties": False},
        action={"kind": "read", "scope": "local", "reversible": True},
        handler=mission_ready_steps,
    )

    def mission_dispatch_plan(payload):
        return mission_store.get_dispatch_plan(
            payload["mission_id"], max_workers=payload.get("max_workers", 1),
        )

    tool_registry.register(
        name="mission.dispatch_plan",
        description="Read bounded dependency-ready dispatch candidates and a worker ceiling; planning only, never dispatches or starts parallel execution.",
        input_schema={"type": "object", "properties": {
            "mission_id": {"type": "integer"},
            "max_workers": {"type": "integer"},
        }, "required": ["mission_id"], "additionalProperties": False},
        action={"kind": "read", "scope": "local", "reversible": True},
        handler=mission_dispatch_plan,
    )

    def mission_recovery_status(payload):
        return mission_store.get_recovery_status(payload["mission_id"])

    tool_registry.register(
        name="mission.recovery_status",
        description="Read safe mission recovery classification, step counts and step IDs; excludes all plans, inputs, results and error details.",
        input_schema={"type": "object", "properties": {
            "mission_id": {"type": "integer"},
        }, "required": ["mission_id"], "additionalProperties": False},
        action={"kind": "read", "scope": "local", "reversible": True},
        handler=mission_recovery_status,
    )

    def mission_worker_status(payload):
        return mission_store.get_worker_status(
            payload["mission_id"],
            stale_after_seconds=payload.get("stale_after_seconds", 30),
        )

    tool_registry.register(
        name="mission.worker_status",
        description="Read worker identity and heartbeat age. A stale heartbeat is diagnostic only and never reclaims or replays work.",
        input_schema={"type": "object", "properties": {
            "mission_id": {"type": "integer"},
            "stale_after_seconds": {"type": "integer"},
        }, "required": ["mission_id"], "additionalProperties": False},
        action={"kind": "read", "scope": "local", "reversible": True},
        handler=mission_worker_status,
    )

    def mission_snapshot(payload):
        return mission_store.get_execution_snapshot(
            payload["mission_id"], event_limit=payload.get("event_limit", 20),
        )

    tool_registry.register(
        name="mission.snapshot",
        description="Read a bounded mission overview with aggregate step counts and safe audit metadata; excludes plans, step inputs and results.",
        input_schema={"type": "object", "properties": {
            "mission_id": {"type": "integer"},
            "event_limit": {"type": "integer"},
        }, "required": ["mission_id"], "additionalProperties": False},
        action={"kind": "read", "scope": "local", "reversible": True},
        handler=mission_snapshot,
    )

    def mission_event_page(payload):
        return mission_store.list_event_page(
            payload["mission_id"],
            before_id=payload.get("before_id"),
            limit=payload.get("limit", 100),
        )

    tool_registry.register(
        name="mission.events",
        description="Read one bounded, cursor-paginated page of mission audit metadata without event detail payloads.",
        input_schema={"type": "object", "properties": {
            "mission_id": {"type": "integer"},
            "before_id": {"type": "integer"},
            "limit": {"type": "integer"},
        }, "required": ["mission_id"], "additionalProperties": False},
        action={"kind": "read", "scope": "local", "reversible": True},
        handler=mission_event_page,
    )

    def retry_interrupted_step(payload):
        step_id = payload["step_id"]
        if re.search(
            r"\b(?:do\s+not|don't|dont|never|not|avoid|without)\b.{0,48}\b(retry|rerun|re-run|repeat)\b",
            user_request, re.IGNORECASE,
        ):
            raise MissionPlanError("The user's request does not authorize retrying this step.")
        if not re.search(r"\b(retry|rerun|re-run|repeat)\b", user_request, re.IGNORECASE):
            raise MissionPlanError("The user must explicitly request retrying an interrupted step.")
        if not _request_has_exact_identifier(user_request, payload["mission_id"]):
            raise MissionPlanError("The exact mission ID must be named in the user's retry request.")
        if not _request_has_exact_identifier(user_request, step_id):
            raise MissionPlanError("The exact interrupted step ID must be named in the user's request.")
        runner.retry_interrupted_step(payload["mission_id"], step_id)
        return {"mission_id": payload["mission_id"], "step_id": step_id, "status": "PENDING"}

    tool_registry.register(
        name="mission.retry_interrupted_step",
        description="Reset one uncertain interrupted mission step only when the user explicitly requests retry and names its exact step ID. Review possible external side effects before retrying.",
        input_schema={"type": "object", "properties": {
            "mission_id": {"type": "integer"}, "step_id": {"type": "string"},
        }, "required": ["mission_id", "step_id"], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=retry_interrupted_step,
    )

    def recover_interrupted_mission(payload):
        mission_id = payload["mission_id"]
        if re.search(
            r"\b(?:do\s+not|don't|dont|never|not|avoid|without)\b.{0,48}\b(recover|recovery|resume)\b",
            user_request, re.IGNORECASE,
        ):
            raise MissionPlanError("The user's request does not authorize mission recovery.")
        if not re.search(r"\b(recover|recovery|resume)\b", user_request, re.IGNORECASE):
            raise MissionPlanError("The user must explicitly request recovery of the interrupted mission.")
        if not _request_has_exact_identifier(user_request, mission_id):
            raise MissionPlanError("The exact mission ID must be named in the user's recovery request.")
        return runner.recover_interrupted_mission(mission_id)

    tool_registry.register(
        name="mission.recover_interrupted",
        description="Recover a stale RUNNING mission only after the user explicitly requests recovery and names its exact mission ID. Marks in-flight steps INTERRUPTED; never retries them.",
        input_schema={"type": "object", "properties": {
            "mission_id": {"type": "integer"},
        }, "required": ["mission_id"], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=recover_interrupted_mission,
    )

    def cancel_mission(payload):
        mission_id = payload["mission_id"]
        if re.search(
            r"\b(?:do\s+not|don't|dont|never|not|avoid|without)\b.{0,48}\b(cancel|cancellation|cancelled|cancelling)\b",
            user_request, re.IGNORECASE,
        ):
            raise MissionPlanError("The user's request does not authorize mission cancellation.")
        if not re.search(
            r"\b(cancel|cancellation|cancelled|cancelling)\b",
            user_request, re.IGNORECASE,
        ):
            raise MissionPlanError("The user must explicitly request mission cancellation.")
        if not _request_has_exact_identifier(user_request, mission_id):
            raise MissionPlanError("The exact mission ID must be named in the user's cancellation request.")
        accepted = mission_store.request_cancel(mission_id)
        mission = mission_store.get(mission_id)
        return {
            "mission_id": mission_id,
            "accepted": accepted,
            "status": "CANCELLATION_REQUESTED" if mission["status"] == "RUNNING" and mission.get("cancel_requested") else mission["status"],
        }

    tool_registry.register(
        name="mission.cancel",
        description="Cancel a mission only when the user explicitly requests cancellation and names its exact mission ID. Running work is cancelled gracefully at a safe step boundary; an in-flight specialist is not forcibly terminated.",
        input_schema={"type": "object", "properties": {
            "mission_id": {"type": "integer"},
        }, "required": ["mission_id"], "additionalProperties": False},
        action={"kind": "cancel", "scope": "local", "reversible": False},
        handler=cancel_mission,
    )

    def mission_should_stop():
        context = dict(permission_context() or {})
        return (
            context.get("emergency_stopped") is True
            or context.get("task_active") is False
        )

    tool_registry.register(
        name="mission.run", description="Run or resume a bounded mission through registered, permission-checked tools.",
        input_schema={"type": "object", "properties": {
            "mission_id": {"type": "integer"},
        }, "required": ["mission_id"], "additionalProperties": False},
        action={"kind": "write", "scope": "local", "reversible": True},
        handler=lambda payload: runner.run(
            payload["mission_id"], should_stop=mission_should_stop,
        ),
    )
    return runner
