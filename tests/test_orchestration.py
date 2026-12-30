import pytest

from manisha.core.missions import MissionStore
from manisha.core.orchestration import (
    MissionPlanError, MissionRunner, SpecialistError, SpecialistRegistry,
    register_mission_tools, validate_mission_plan,
)


def plan(steps=None):
    return {"steps": steps or [
        {"id": "research", "title": "Gather facts", "specialist": "research",
         "capability": "research.summarize", "input": {"topic": "dispatch SLA"}},
        {"id": "qa", "title": "Check result", "specialist": "qa",
         "capability": "qa.review", "input": {"strict": True}},
    ]}


def specialists(calls):
    registry = SpecialistRegistry()
    registry.register(
        "research", {"research.summarize"},
        lambda capability, payload: calls.append((capability, payload)) or {"summary": "ready"},
    )
    registry.register(
        "qa", {"qa.review"},
        lambda capability, payload: calls.append((capability, payload)) or {"passed": True},
    )
    return registry


def test_specialist_registry_only_dispatches_registered_capabilities():
    calls = []
    registry = specialists(calls)
    assert registry.dispatch("research", "research.summarize", {"topic": "SLA"}) == {"summary": "ready"}
    with pytest.raises(SpecialistError, match="not allowed"):
        registry.dispatch("research", "qa.review", {})
    with pytest.raises(SpecialistError, match="not registered"):
        registry.dispatch("shell", "run.command", {})
    assert len(calls) == 1


@pytest.mark.parametrize("bad_plan", [
    None, {}, {"steps": []}, {"steps": [{}]},
    {"steps": [{"id": "x", "title": "Run", "specialist": "shell",
                "capability": "shell.exec", "command": "whoami"}]},
    {"steps": [
        {"id": "same", "title": "One", "specialist": "research", "capability": "research.summarize"},
        {"id": "same", "title": "Two", "specialist": "research", "capability": "research.summarize"},
    ]},
])
def test_mission_plan_rejects_invalid_or_executable_payloads(bad_plan):
    with pytest.raises(MissionPlanError):
        validate_mission_plan(bad_plan)


def test_mission_runner_executes_steps_and_persists_progress_and_results(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    calls = []
    mission_id = store.create("Prepare dispatch brief", plan=plan())
    result = MissionRunner(store, specialists(calls)).run(mission_id)

    assert result["status"] == "COMPLETED"
    assert result["mission"]["progress"] == 100
    assert [call[0] for call in calls] == ["research.summarize", "qa.review"]
    steps = store.list_step_runs(mission_id)
    assert [step["status"] for step in steps] == ["COMPLETED", "COMPLETED"]
    assert steps[0]["result"] == {"summary": "ready"}
    assert any(event["event_type"] == "step_completed" for event in store.list_events(mission_id))


def test_mission_runner_blocks_on_specialist_error_and_resumes_after_fix(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prepare dispatch brief", plan=plan())
    registry = SpecialistRegistry()
    attempts = {"count": 0}

    def flaky(capability, payload):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("provider temporarily unavailable")
        return {"ok": True}

    registry.register("research", {"research.summarize"}, flaky)
    registry.register("qa", {"qa.review"}, lambda capability, payload: {"passed": True})
    runner = MissionRunner(store, registry)

    blocked = runner.run(mission_id)
    assert blocked["status"] == "BLOCKED"
    assert store.get(mission_id)["status"] == "BLOCKED"
    assert store.list_step_runs(mission_id)[0]["attempts"] == 1

    resumed = runner.run(mission_id)
    assert resumed["status"] == "COMPLETED"
    assert store.list_step_runs(mission_id)[0]["attempts"] == 2


def test_mission_runner_pause_is_persisted_before_next_step(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    calls = []
    mission_id = store.create("Prepare dispatch brief", plan=plan())
    result = MissionRunner(store, specialists(calls)).run(mission_id, should_stop=lambda: True)
    assert result["status"] == "PAUSED"
    assert store.get(mission_id)["progress"] == 0
    assert calls == []


def test_mission_runner_does_not_repeat_completed_steps_on_resume(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    calls = []
    mission_id = store.create("Prepare dispatch brief", plan=plan())
    runner = MissionRunner(store, specialists(calls))
    runner.run(mission_id)
    assert len(calls) == 2
    assert runner.run(mission_id)["status"] == "COMPLETED"
    assert len(calls) == 2


def test_specialist_registry_rejects_duplicate_and_invalid_registration():
    registry = SpecialistRegistry()
    handler = lambda capability, payload: {}
    registry.register("research", {"research.summarize"}, handler)
    with pytest.raises(ValueError, match="already registered"):
        registry.register("research", {"research.summarize"}, handler)
    with pytest.raises(ValueError):
        registry.register("bad name", {"research.summarize"}, handler)


def test_mission_tools_run_only_existing_registered_tools(tmp_path):
    from manisha.core.tool_registry import ToolRegistry

    calls = []
    tools = ToolRegistry()
    tools.register(
        "research.lookup", "Look up a topic",
        {"type": "object", "properties": {"topic": {"type": "string"}},
         "required": ["topic"], "additionalProperties": False},
        {"kind": "read", "scope": "local"},
        lambda payload: calls.append(payload["topic"]) or {"facts": ["one"]},
    )
    store = MissionStore(tmp_path / "missions.sqlite")
    register_mission_tools(tools, store)
    created = tools.call("mission.create", {
        "title": "Research dispatch",
        "plan": {"steps": [{
            "id": "lookup", "title": "Look up topic",
            "specialist": "research", "capability": "research.lookup",
            "input": {"topic": "dispatch"},
        }]},
    })
    mission_id = created["result"]["mission_id"]
    result = tools.call("mission.run", {"mission_id": mission_id})
    assert result["status"] == "success"
    assert result["result"]["status"] == "COMPLETED"
    assert calls == ["dispatch"]


def test_mission_runner_blocks_when_registered_tool_permission_denies(tmp_path):
    from manisha.core.tool_registry import ToolRegistry

    tools = ToolRegistry()
    tools.register(
        "files.copy", "Copy a file",
        {"type": "object", "properties": {"source": {"type": "string"}},
         "required": ["source"], "additionalProperties": False},
        {"kind": "write", "scope": "local", "reversible": True},
        lambda payload: {"copied": payload["source"]},
    )
    store = MissionStore(tmp_path / "missions.sqlite")
    register_mission_tools(
        tools, store, permission_context=lambda: {"autonomy_level": 1}
    )
    mission_id = store.create("Copy file", plan={"steps": [{
        "id": "copy", "title": "Copy", "specialist": "files",
        "capability": "files.copy", "input": {"source": "report.txt"},
    }]})
    result = tools.call("mission.run", {"mission_id": mission_id})
    assert result["result"]["status"] == "BLOCKED"
    assert store.list_step_runs(mission_id)[0]["status"] == "FAILED"


def test_mission_tool_propagates_emergency_stop_between_steps(tmp_path):
    from manisha.core.tool_registry import ToolRegistry

    tools = ToolRegistry()
    state = {"emergency_stopped": False}
    calls = []

    def first_step(payload):
        calls.append("first")
        state["emergency_stopped"] = True
        return {"done": True}

    tools.register(
        "research.first", "First safe step",
        {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        {"kind": "read", "scope": "local"},
        first_step,
    )
    tools.register(
        "research.second", "Second safe step",
        {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        {"kind": "read", "scope": "local"},
        lambda payload: calls.append("second") or {"done": True},
    )
    store = MissionStore(tmp_path / "missions.sqlite")
    register_mission_tools(
        tools, store,
        permission_context=lambda: {
            "autonomy_level": 1,
            "emergency_stopped": state["emergency_stopped"],
        },
    )
    mission_id = store.create("Stop between steps", plan={"steps": [
        {"id": "first", "title": "First", "specialist": "research",
         "capability": "research.first", "input": {}},
        {"id": "second", "title": "Second", "specialist": "research",
         "capability": "research.second", "input": {}},
    ]})

    result = tools.call("mission.run", {"mission_id": mission_id})

    assert result["status"] == "success"
    assert result["result"]["status"] == "PAUSED"
    assert calls == ["first"]
    assert store.get(mission_id)["status"] == "PAUSED"
    assert [step["status"] for step in store.list_step_runs(mission_id)] == [
        "COMPLETED", "PENDING"
    ]


def test_mission_runner_does_not_persist_exception_details_or_secrets(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Protect error details", plan={"steps": [{
        "id": "private", "title": "Fail safely", "specialist": "research",
        "capability": "research.summarize", "input": {},
    }]})
    registry = SpecialistRegistry()
    registry.register(
        "research", {"research.summarize"},
        lambda capability, payload: (_ for _ in ()).throw(
            RuntimeError("api_key=TOP-SECRET-123")
        ),
    )

    result = MissionRunner(store, registry).run(mission_id)
    stored_step = store.list_step_runs(mission_id)[0]
    event_text = " ".join(str(event) for event in store.list_events(mission_id))

    assert result["status"] == "BLOCKED"
    assert "TOP-SECRET-123" not in result["error"]
    assert "TOP-SECRET-123" not in (stored_step["error"] or "")
    assert "TOP-SECRET-123" not in event_text
    assert "details were withheld" in result["error"]
