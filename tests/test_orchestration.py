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
    registry.register("research", {"research.summarize"},
                      lambda capability, payload: calls.append((capability, payload)) or {"summary": "ready"})
    registry.register("qa", {"qa.review"},
                      lambda capability, payload: calls.append((capability, payload)) or {"passed": True})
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
    assert runner.run(mission_id)["status"] == "BLOCKED"
    assert store.get(mission_id)["status"] == "BLOCKED"
    assert store.list_step_runs(mission_id)[0]["attempts"] == 1
    assert runner.run(mission_id)["status"] == "COMPLETED"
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
    tools.register("research.lookup", "Look up a topic",
        {"type": "object", "properties": {"topic": {"type": "string"}},
         "required": ["topic"], "additionalProperties": False},
        {"kind": "read", "scope": "local"},
        lambda payload: calls.append(payload["topic"]) or {"facts": ["one"]})
    store = MissionStore(tmp_path / "missions.sqlite")
    register_mission_tools(tools, store)
    created = tools.call("mission.create", {"title": "Research dispatch", "plan": {"steps": [
        {"id": "lookup", "title": "Look up topic", "specialist": "research",
         "capability": "research.lookup", "input": {"topic": "dispatch"}}]}}, autonomy_level=2)
    mission_id = created["result"]["mission_id"]
    result = tools.call("mission.run", {"mission_id": mission_id}, autonomy_level=2)
    assert result["status"] == "success"
    assert result["result"]["status"] == "COMPLETED"
    assert calls == ["dispatch"]


def test_mission_runner_blocks_when_registered_tool_permission_denies(tmp_path):
    from manisha.core.tool_registry import ToolRegistry
    tools = ToolRegistry()
    tools.register("files.copy", "Copy a file",
        {"type": "object", "properties": {"source": {"type": "string"}},
         "required": ["source"], "additionalProperties": False},
        {"kind": "write", "scope": "local", "reversible": True},
        lambda payload: {"copied": payload["source"]})
    store = MissionStore(tmp_path / "missions.sqlite")
    register_mission_tools(tools, store, permission_context=lambda: {"autonomy_level": 1})
    mission_id = store.create("Copy file", plan={"steps": [
        {"id": "copy", "title": "Copy", "specialist": "files",
         "capability": "files.copy", "input": {"source": "report.txt"}}]})
    result = tools.call("mission.run", {"mission_id": mission_id}, autonomy_level=2)
    assert result["status"] == "success"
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
    tools.register("research.first", "First safe step",
        {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        {"kind": "read", "scope": "local"}, first_step)
    tools.register("research.second", "Second safe step",
        {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        {"kind": "read", "scope": "local"},
        lambda payload: calls.append("second") or {"done": True})
    store = MissionStore(tmp_path / "missions.sqlite")
    register_mission_tools(tools, store, permission_context=lambda: {
        "autonomy_level": 1, "emergency_stopped": state["emergency_stopped"]})
    mission_id = store.create("Stop between steps", plan={"steps": [
        {"id": "first", "title": "First", "specialist": "research",
         "capability": "research.first", "input": {}},
        {"id": "second", "title": "Second", "specialist": "research",
         "capability": "research.second", "input": {}}]})
    result = tools.call("mission.run", {"mission_id": mission_id}, autonomy_level=2)
    assert result["status"] == "success"
    assert result["result"]["status"] == "PAUSED"
    assert calls == ["first"]
    assert store.get(mission_id)["status"] == "PAUSED"
    assert [step["status"] for step in store.list_step_runs(mission_id)] == ["COMPLETED", "PENDING"]


def test_mission_runner_redacts_and_bounds_successful_results(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Protect successful result", plan={"steps": [
        {"id": "private", "title": "Return private data", "specialist": "research",
         "capability": "research.summarize", "input": {}}]})
    registry = SpecialistRegistry()
    registry.register("research", {"research.summarize"}, lambda capability, payload: {
        "api_key": "TOP-SECRET-123", "summary": "x" * 40_000})
    result = MissionRunner(store, registry).run(mission_id)
    stored = store.list_step_runs(mission_id)[0]["result"]
    assert result["status"] == "COMPLETED"
    assert "TOP-SECRET-123" not in str(stored)
    assert "[REDACTED]" in str(stored)
    assert len(str(stored)) < 20_000


def test_mission_plan_rejects_oversized_or_deep_step_input():
    huge = "x" * 20_000
    too_large = plan([{"id": "large", "title": "Large input", "specialist": "research",
                       "capability": "research.summarize", "input": {"text": huge}}])
    with pytest.raises(MissionPlanError, match="16 KB"):
        validate_mission_plan(too_large)

    nested = {"value": "x"}
    for _ in range(10):
        nested = {"child": nested}
    too_deep = plan([{"id": "deep", "title": "Deep input", "specialist": "research",
                      "capability": "research.summarize", "input": nested}])
    with pytest.raises(MissionPlanError, match="nesting"):
        validate_mission_plan(too_deep)


def test_mission_create_tool_rejects_invalid_plan_before_persisting(tmp_path):
    from manisha.core.tool_registry import ToolRegistry

    registry = ToolRegistry()
    store = MissionStore(tmp_path / "missions.sqlite")
    register_mission_tools(registry, store)
    invalid_plan = {"steps": [{"id": "run", "title": "Run shell", "specialist": "shell",
                               "capability": "shell.exec", "command": "whoami"}]}
    with pytest.raises(MissionPlanError):
        registry.call("mission.create", {"title": "Invalid plan", "plan": invalid_plan},
                      autonomy_level=2)
    assert store.list() == []


def test_specialist_result_redacts_credentials_and_authorization_fields(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Redact all credentials", plan={"steps": [
        {"id": "result", "title": "Return credentials", "specialist": "research",
         "capability": "research.summarize", "input": {}}]})
    registry = SpecialistRegistry()
    registry.register("research", {"research.summarize"}, lambda capability, payload: {
        "credential": "hidden-one", "authorization": "Bearer hidden-two",
        "nested": {"client_secret": "hidden-three"}})
    MissionRunner(store, registry).run(mission_id)
    stored = store.list_step_runs(mission_id)[0]["result"]
    assert "hidden-one" not in str(stored)
    assert "hidden-two" not in str(stored)
    assert "hidden-three" not in str(stored)
    assert "[REDACTED]" in str(stored)


def test_task_cancellation_marks_step_interrupted_and_pauses_mission(tmp_path):
    from manisha.core.task_session import TaskCancelledError, TaskSession
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Stop during tool", plan=plan())
    session = TaskSession()
    registry = SpecialistRegistry()
    def stop_during_action(capability, payload):
        session.stop("emergency_stop")
        raise TaskCancelledError("emergency_stop")
    registry.register("research", {"research.summarize"}, stop_during_action)
    result = MissionRunner(store, registry).run(
        mission_id,
        should_stop=lambda: not session.is_active(),
    )
    assert result["status"] == "PAUSED"
    assert result["interrupted_step"] == "research"
    assert store.get(mission_id)["status"] == "PAUSED"
    step = store.list_step_runs(mission_id)[0]
    assert step["status"] == "INTERRUPTED"
    assert step["attempts"] == 1


def test_mission_run_never_retries_interrupted_step_automatically(tmp_path):
    from manisha.core.task_session import TaskCancelledError
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("No automatic duplicate", plan=plan([{
        "id": "upload", "title": "Upload report", "specialist": "research",
        "capability": "research.upload", "input": {},
    }]))
    calls = []
    registry = SpecialistRegistry()
    def uncertain_action(capability, payload):
        calls.append("attempt")
        raise TaskCancelledError("emergency_stop")
    registry.register("research", {"research.upload"}, uncertain_action)
    runner = MissionRunner(store, registry)
    assert runner.run(mission_id)["status"] == "PAUSED"
    result = runner.run(mission_id)
    assert result["status"] == "PAUSED"
    assert "explicitly request retry" in result["reason"].casefold()
    assert calls == ["attempt"]
    assert store.list_step_runs(mission_id)[0]["attempts"] == 1


def test_explicit_retry_resets_only_the_named_interrupted_step(tmp_path):
    from manisha.core.task_session import TaskCancelledError
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Explicitly retry", plan=plan([{
        "id": "lookup", "title": "Look up", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }]))
    calls = []
    registry = SpecialistRegistry()
    def one_cancel(capability, payload):
        calls.append("attempt")
        if len(calls) == 1:
            raise TaskCancelledError("user_cancelled")
        return {"ok": True}
    registry.register("research", {"research.lookup"}, one_cancel)
    runner = MissionRunner(store, registry)
    assert runner.run(mission_id)["status"] == "PAUSED"
    assert runner.retry_interrupted_step(mission_id, "lookup") is True
    assert runner.run(mission_id)["status"] == "COMPLETED"
    assert calls == ["attempt", "attempt"]


def test_stop_after_last_successful_step_pauses_before_completion(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Stop after final action", plan={"steps": [
        {"id": "only", "title": "Only step", "specialist": "research",
         "capability": "research.lookup", "input": {}}
    ]})
    calls = []
    registry = SpecialistRegistry()
    registry.register(
        "research", {"research.lookup"},
        lambda capability, payload: calls.append((capability, payload)) or {"ok": True},
    )
    runner = MissionRunner(store, registry)
    result = runner.run(mission_id, should_stop=lambda: bool(calls))
    assert result["status"] == "PAUSED"
    assert store.get(mission_id)["progress"] == 100
    assert store.get(mission_id)["status"] == "PAUSED"
    assert runner.run(mission_id)["status"] == "COMPLETED"
    assert len(calls) == 1


def test_retry_tool_requires_user_request_to_name_retry_and_exact_step_id(tmp_path):
    from manisha.core.tool_registry import ToolRegistry
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Guard retry tool")
    store.initialize_step_runs(mission_id, [{
        "id": "upload_report", "title": "Upload report", "specialist": "files",
        "capability": "files.upload", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "upload_report")
    store.record_step_interrupted(mission_id, "upload_report")
    store.transition(mission_id, "PAUSED")

    registry = ToolRegistry()
    register_mission_tools(registry, store, user_request="Please continue the mission.")
    with pytest.raises(MissionPlanError, match="explicitly request"):
        registry.call("mission.retry_interrupted_step",
                      {"mission_id": mission_id, "step_id": "upload_report"},
                      autonomy_level=2)

    registry2 = ToolRegistry()
    register_mission_tools(registry2, store, user_request=f"Retry upload_report in mission {mission_id}.")
    result = registry2.call("mission.retry_interrupted_step",
                            {"mission_id": mission_id, "step_id": "upload_report"},
                            autonomy_level=2)
    assert result["status"] == "success"
    assert store.list_step_runs(mission_id)[0]["status"] == "PENDING"


@pytest.mark.parametrize("bad_id", [0, -1, True, "1"])
def test_retry_interrupted_step_rejects_invalid_mission_ids(tmp_path, bad_id):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises((KeyError, ValueError, TypeError)):
        store.reset_interrupted_step(bad_id, "step")


def test_retry_tool_rejects_negated_retry_request(tmp_path):
    from manisha.core.tool_registry import ToolRegistry
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Respect no retry", plan=plan([{
        "id": "upload_report", "title": "Upload", "specialist": "files",
        "capability": "files.upload", "input": {},
    }]))
    store.initialize_step_runs(mission_id, validate_mission_plan(plan([{
        "id": "upload_report", "title": "Upload", "specialist": "files",
        "capability": "files.upload", "input": {},
    }])))
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "upload_report")
    store.record_step_interrupted(mission_id, "upload_report")
    store.transition(mission_id, "PAUSED")
    registry = ToolRegistry()
    register_mission_tools(registry, store, user_request="Do not retry upload_report.")
    with pytest.raises(MissionPlanError, match="does not authorize"):
        registry.call("mission.retry_interrupted_step",
                      {"mission_id": mission_id, "step_id": "upload_report"},
                      autonomy_level=2)
    assert store.list_step_runs(mission_id)[0]["status"] == "INTERRUPTED"


def test_retry_tool_requires_exact_step_id_token(tmp_path):
    from manisha.core.tool_registry import ToolRegistry
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Exact step ID", plan=plan([{
        "id": "upload", "title": "Upload", "specialist": "files",
        "capability": "files.upload", "input": {},
    }]))
    store.initialize_step_runs(mission_id, validate_mission_plan(plan([{
        "id": "upload", "title": "Upload", "specialist": "files",
        "capability": "files.upload", "input": {},
    }])))
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "upload")
    store.record_step_interrupted(mission_id, "upload")
    store.transition(mission_id, "PAUSED")
    registry = ToolRegistry()
    register_mission_tools(registry, store, user_request=f"Retry upload_report in mission {mission_id}.")
    with pytest.raises(MissionPlanError, match="exact interrupted step ID"):
        registry.call("mission.retry_interrupted_step",
                      {"mission_id": mission_id, "step_id": "upload"},
                      autonomy_level=2)


def test_mission_tool_converts_task_session_revocation_to_typed_cancellation(tmp_path):
    from manisha.core.tool_registry import ToolRegistry
    tools = ToolRegistry()
    calls = []
    tools.register("research.lookup", "Look up a topic",
        {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        {"kind": "read", "scope": "local"},
        lambda payload: calls.append("executed") or {"ok": True})
    store = MissionStore(tmp_path / "missions.sqlite")
    context_calls = {"count": 0}
    def permission_context():
        context_calls["count"] += 1
        # First call is the between-step stop check; the next call is the
        # inner tool boundary, where the session has already been revoked.
        return {
            "autonomy_level": 1,
            "task_active": context_calls["count"] == 1,
            "emergency_stopped": context_calls["count"] > 1,
        }
    register_mission_tools(tools, store, permission_context=permission_context)
    mission_id = store.create("Stop at nested tool boundary", plan={"steps": [
        {"id": "lookup", "title": "Lookup", "specialist": "research",
         "capability": "research.lookup", "input": {}}
    ]})
    result = tools.call("mission.run", {"mission_id": mission_id}, autonomy_level=2)
    assert result["status"] == "success"
    assert result["result"]["status"] == "PAUSED"
    assert store.list_step_runs(mission_id)[0]["status"] == "INTERRUPTED"
    assert calls == []



def test_mission_run_pauses_before_start_when_task_session_is_inactive(tmp_path):
    from manisha.core.tool_registry import ToolRegistry
    tools = ToolRegistry()
    calls = []
    tools.register("research.lookup", "Look up a topic",
        {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        {"kind": "read", "scope": "local"},
        lambda payload: calls.append("called") or {"ok": True})
    store = MissionStore(tmp_path / "missions.sqlite")
    register_mission_tools(
        tools, store,
        permission_context=lambda: {"autonomy_level": 1, "task_active": False},
    )
    mission_id = store.create("Do not start after task stop", plan={"steps": [{
        "id": "lookup", "title": "Lookup", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }]})
    result = tools.call("mission.run", {"mission_id": mission_id}, autonomy_level=2)
    assert result["status"] == "success"
    assert result["result"]["status"] == "PAUSED"
    assert store.list_step_runs(mission_id)[0]["status"] == "PENDING"
    assert calls == []


def test_mission_run_pauses_between_steps_when_task_session_is_revoked(tmp_path):
    from manisha.core.tool_registry import ToolRegistry
    tools = ToolRegistry()
    state = {"task_active": True}
    calls = []

    def finish_first(payload):
        calls.append("first")
        state["task_active"] = False
        return {"ok": True}

    for name in ("first", "second"):
        tools.register(
            f"research.{name}", f"Run {name}",
            {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
            {"kind": "read", "scope": "local"},
            finish_first if name == "first" else lambda payload: calls.append("second") or {"ok": True},
        )
    store = MissionStore(tmp_path / "missions.sqlite")
    register_mission_tools(
        tools, store,
        permission_context=lambda: {
            "autonomy_level": 1, "task_active": state["task_active"],
        },
    )
    mission_id = store.create("Pause between actions", plan={"steps": [
        {"id": "first", "title": "First", "specialist": "research",
         "capability": "research.first", "input": {}},
        {"id": "second", "title": "Second", "specialist": "research",
         "capability": "research.second", "input": {}},
    ]})
    result = tools.call("mission.run", {"mission_id": mission_id}, autonomy_level=2)
    assert result["result"]["status"] == "PAUSED"
    assert calls == ["first"]
    assert [item["status"] for item in store.list_step_runs(mission_id)] == [
        "COMPLETED", "PENDING",
    ]


def test_mission_run_emergency_stop_pauses_before_start_without_interruption(tmp_path):
    from manisha.core.tool_registry import ToolRegistry
    tools = ToolRegistry()
    calls = []
    tools.register("research.lookup", "Look up a topic",
        {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        {"kind": "read", "scope": "local"},
        lambda payload: calls.append("called") or {"ok": True})
    store = MissionStore(tmp_path / "missions.sqlite")
    register_mission_tools(
        tools, store,
        permission_context=lambda: {"autonomy_level": 1, "emergency_stopped": True},
    )
    mission_id = store.create("Emergency stop before start", plan={"steps": [{
        "id": "lookup", "title": "Lookup", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }]})
    result = tools.call("mission.run", {"mission_id": mission_id}, autonomy_level=2)
    assert result["result"]["status"] == "PAUSED"
    assert store.list_step_runs(mission_id)[0]["status"] == "PENDING"
    assert calls == []
