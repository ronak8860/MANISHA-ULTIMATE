"""Bounded specialist dispatch and resumable, step-by-step mission execution.

Specialists are trusted in-process handlers registered by application code. Plans
cannot provide Python, shell commands, module paths or executable source.
"""
from dataclasses import dataclass
import re


class SpecialistError(ValueError):
    """Raised when a specialist or capability is not registered."""


class MissionPlanError(ValueError):
    """Raised when a mission plan is malformed or exceeds safety limits."""


@dataclass(frozen=True)
class Specialist:
    name: str
    capabilities: frozenset
    handler: object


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
        allowed = frozenset(capabilities)
        if any(not isinstance(item, str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{1,63}", item)
               for item in allowed):
            raise ValueError("Specialist capabilities must be lowercase identifiers.")
        if not callable(handler):
            raise ValueError("Specialist handler must be callable.")
        self._specialists[name] = Specialist(name, allowed, handler)

    def describe(self):
        return [
            {"name": item.name, "capabilities": sorted(item.capabilities)}
            for item in self._specialists.values()
        ]

    def dispatch(self, specialist, capability, payload):
        item = self._specialists.get(specialist)
        if item is None:
            raise SpecialistError(f"Specialist {specialist!r} is not registered.")
        if capability not in item.capabilities:
            raise SpecialistError(
                f"Specialist {specialist!r} is not allowed to use {capability!r}."
            )
        if not isinstance(payload, dict):
            raise MissionPlanError("Specialist input must be an object.")
        return item.handler(capability, dict(payload))


def validate_mission_plan(plan):
    if not isinstance(plan, dict) or set(plan) != {"steps"}:
        raise MissionPlanError("Mission plan must contain only a steps array.")
    steps = plan["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
        raise MissionPlanError("Mission plan must contain between 1 and 100 steps.")
    seen = set()
    normalized = []
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise MissionPlanError(f"Step {index + 1} must be an object.")
        required = {"id", "title", "specialist", "capability"}
        if not required.issubset(step) or set(step) - (required | {"input"}):
            raise MissionPlanError(f"Step {index + 1} has missing or unsupported fields.")
        step_id, title = step["id"], step["title"]
        specialist, capability = step["specialist"], step["capability"]
        payload = step.get("input", {})
        if not isinstance(step_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", step_id):
            raise MissionPlanError(f"Step {index + 1} has an invalid id.")
        if step_id in seen:
            raise MissionPlanError(f"Duplicate step id: {step_id}.")
        seen.add(step_id)
        if not isinstance(title, str) or not title.strip() or len(title) > 200:
            raise MissionPlanError(f"Step {step_id} needs a title of 1–200 characters.")
        if not isinstance(specialist, str) or not isinstance(capability, str):
            raise MissionPlanError(f"Step {step_id} needs a specialist and capability.")
        if not isinstance(payload, dict):
            raise MissionPlanError(f"Step {step_id} input must be an object.")
        normalized.append({
            "id": step_id, "title": title.strip(), "specialist": specialist,
            "capability": capability, "input": payload,
        })
    return normalized


class MissionRunner:
    """Execute a saved mission plan sequentially and persist every step outcome."""

    def __init__(self, mission_store, specialists):
        self.store = mission_store
        self.specialists = specialists

    def run(self, mission_id, should_stop=None):
        should_stop = should_stop or (lambda: False)
        mission = self.store.get(mission_id)
        if mission["status"] == "COMPLETED":
            return {"status": "COMPLETED", "mission": mission}
        steps = validate_mission_plan(mission["plan"])
        self.store.initialize_step_runs(mission_id, steps)
        status = self.store.get(mission_id)["status"]
        if status == "QUEUED":
            self.store.transition(mission_id, "PLANNED")
            status = "PLANNED"
        if status in {"PLANNED", "BLOCKED", "PAUSED"}:
            self.store.transition(mission_id, "RUNNING")
        elif status != "RUNNING":
            raise MissionPlanError(f"Mission in {status} state cannot be run.")

        total = len(steps)
        try:
            for step in steps:
                if should_stop():
                    self.store.transition(mission_id, "PAUSED", reason="Execution paused by user.")
                    return {"status": "PAUSED", "mission": self.store.get(mission_id)}
                saved = {item["step_id"]: item for item in self.store.list_step_runs(mission_id)}
                if saved[step["id"]]["status"] == "COMPLETED":
                    continue
                self.store.record_step_started(mission_id, step["id"])
                try:
                    result = self.specialists.dispatch(
                        step["specialist"], step["capability"], step["input"]
                    )
                    self.store.record_step_finished(mission_id, step["id"], result=result)
                except Exception as exc:
                    # Exception text may contain API responses, file paths or secrets.
                    # Persist only a fixed safe message in Mission Control and events.
                    safe_error = "Step execution failed; details were withheld."
                    self.store.record_step_finished(
                        mission_id, step["id"], error=safe_error
                    )
                    self.store.transition(
                        mission_id, "BLOCKED",
                        reason=f"Step {step['id']} failed; retry after resolving the issue.",
                    )
                    return {
                        "status": "BLOCKED", "failed_step": step["id"],
                        "error": safe_error,
                        "mission": self.store.get(mission_id),
                    }
                completed = sum(
                    item["status"] == "COMPLETED"
                    for item in self.store.list_step_runs(mission_id)
                )
                self.store.update_progress(
                    mission_id, int(completed * 100 / total),
                    detail=f"Completed {completed} of {total} mission steps.",
                )
            self.store.transition(mission_id, "COMPLETED", reason="All mission steps completed.")
            return {"status": "COMPLETED", "mission": self.store.get(mission_id)}
        except Exception:
            current = self.store.get(mission_id)["status"]
            if current == "RUNNING":
                self.store.transition(mission_id, "FAILED", reason="Mission runner stopped unexpectedly.")
            raise


def register_mission_tools(tool_registry, mission_store, permission_context=None):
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
            result = registry.call(capability, payload, **context)
            if result.get("status") != "success":
                raise RuntimeError(result.get("reason") or "Tool was not permitted.")
            return result.get("result")
        specialists.register(specialist, capabilities, dispatch)

    runner = MissionRunner(mission_store, specialists)
    tool_registry.register(
        name="mission.create",
        description="Create a persistent multi-step plan using registered specialists and capabilities.",
        input_schema={
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short mission title."},
                "plan": {"type": "object", "description": "Object containing a steps array."},
            },
            "required": ["title", "plan"],
            "additionalProperties": False,
        },
        action={"kind": "read", "scope": "local"},
        handler=lambda payload: {
            "mission_id": mission_store.create(payload["title"], plan=payload["plan"]),
            "status": "QUEUED",
        },
    )
    def should_stop():
        """Re-check live task authorization between mission steps; fail closed."""
        try:
            context = permission_context() or {}
            return bool(context.get("emergency_stopped"))
        except Exception:
            return True

    tool_registry.register(
        name="mission.run",
        description="Run or resume a saved mission sequentially with persisted progress and step outcomes. Emergency Stop pauses before the next step.",
        input_schema={
            "type": "object",
            "properties": {
                "mission_id": {"type": "integer", "description": "ID returned by mission.create."},
            },
            "required": ["mission_id"],
            "additionalProperties": False,
        },
        action={"kind": "read", "scope": "local"},
        handler=lambda payload: runner.run(
            payload["mission_id"], should_stop=should_stop
        ),
    )
    return runner
