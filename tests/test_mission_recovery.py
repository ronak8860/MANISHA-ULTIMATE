import pytest

from manisha.core.missions import InvalidMissionTransition, MissionStore
from manisha.core.orchestration import (
    MissionPlanError, MissionRunner, SpecialistRegistry, register_mission_tools,
)
from manisha.core.tool_registry import ToolRegistry


def steps():
    return [
        {"id": "first", "title": "First step", "specialist": "research",
         "capability": "research.lookup", "input": {"query": "one"}},
        {"id": "second", "title": "Second step", "specialist": "research",
         "capability": "research.lookup", "input": {"query": "two"}},
    ]


def running_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Recover stale execution", plan={"steps": steps()})
    store.initialize_step_runs(mission_id, steps())
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    return store, mission_id


def test_recovery_pauses_mission_and_marks_only_running_steps_interrupted(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    result = store.recover_running_mission(mission_id)
    assert result == {
        "mission_id": mission_id, "status": "PAUSED",
        "interrupted_steps": ["first"],
    }
    mission = store.get(mission_id)
    saved = {item["step_id"]: item for item in store.list_step_runs(mission_id)}
    assert mission["status"] == "PAUSED"
    assert saved["first"]["status"] == "INTERRUPTED"
    assert saved["first"]["attempts"] == 1
    assert saved["second"]["status"] == "PENDING"
    assert saved["first"]["result"] is None


def test_recovery_without_inflight_steps_still_pauses_stale_mission(tmp_path):
    store, mission_id = running_mission(tmp_path)
    result = store.recover_running_mission(mission_id)
    assert result["status"] == "PAUSED"
    assert result["interrupted_steps"] == []
    assert store.get(mission_id)["status"] == "PAUSED"


@pytest.mark.parametrize("status", ["QUEUED", "PLANNED", "PAUSED", "BLOCKED", "FAILED", "COMPLETED", "CANCELLED"])
def test_recovery_rejects_missions_not_currently_running(tmp_path, status):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Wrong state")
    if status != "QUEUED":
        if status == "PLANNED":
            store.transition(mission_id, "PLANNED")
        elif status == "COMPLETED":
            store.transition(mission_id, "PLANNED")
            store.transition(mission_id, "RUNNING")
            store.transition(mission_id, "COMPLETED")
        elif status == "CANCELLED":
            store.transition(mission_id, "CANCELLED")
        elif status == "PAUSED":
            store.transition(mission_id, "PLANNED")
            store.transition(mission_id, "RUNNING")
            store.transition(mission_id, "PAUSED")
        elif status == "BLOCKED":
            store.transition(mission_id, "PLANNED")
            store.transition(mission_id, "BLOCKED")
        elif status == "FAILED":
            store.transition(mission_id, "PLANNED")
            store.transition(mission_id, "RUNNING")
            store.transition(mission_id, "FAILED")
    with pytest.raises(InvalidMissionTransition):
        store.recover_running_mission(mission_id)


def test_recovery_rejects_invalid_and_unknown_mission_ids(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    for value in [True, 0, -1, "1", 1.2, None]:
        with pytest.raises(ValueError):
            store.recover_running_mission(value)
    with pytest.raises(KeyError):
        store.recover_running_mission(999)


def test_recovery_writes_ordered_audit_events(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    store.record_step_started(mission_id, "second")
    store.recover_running_mission(mission_id)
    events = store.list_events(mission_id)
    kinds = [event["event_type"] for event in events]
    assert kinds[-3:] == ["step_interrupted", "step_interrupted", "status_changed"]
    assert events[-1]["from_status"] == "RUNNING"
    assert events[-1]["to_status"] == "PAUSED"


def test_recovery_is_not_repeatable_after_mission_is_paused(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.recover_running_mission(mission_id)
    with pytest.raises(InvalidMissionTransition):
        store.recover_running_mission(mission_id)


def test_recovery_does_not_overwrite_completed_step_result(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    store.record_step_finished(mission_id, "first", result={"saved": True})
    store.record_step_started(mission_id, "second")
    store.recover_running_mission(mission_id)
    saved = {item["step_id"]: item for item in store.list_step_runs(mission_id)}
    assert saved["first"]["status"] == "COMPLETED"
    assert saved["first"]["result"] == {"saved": True}
    assert saved["second"]["status"] == "INTERRUPTED"


def test_runner_recovery_api_marks_stale_run_without_dispatching(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    calls = []
    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"},
                      lambda capability, payload: calls.append(payload))
    runner = MissionRunner(store, registry)
    result = runner.recover_interrupted_mission(mission_id)
    assert result["interrupted_steps"] == ["first"]
    assert calls == []


def test_recovered_mission_cannot_resume_until_each_uncertain_step_is_reviewed(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    store.recover_running_mission(mission_id)
    calls = []
    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"},
                      lambda capability, payload: calls.append(payload) or {"ok": True})
    result = MissionRunner(store, registry).run(mission_id)
    assert result["status"] == "PAUSED"
    assert calls == []


def test_explicitly_reset_interrupted_step_can_resume_after_recovery(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    store.recover_running_mission(mission_id)
    store.reset_interrupted_step(mission_id, "first")
    calls = []
    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"},
                      lambda capability, payload: calls.append(payload["query"]) or {"ok": True})
    result = MissionRunner(store, registry).run(mission_id)
    assert result["status"] == "COMPLETED"
    assert calls == ["one", "two"]



def _interrupted_mission(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    store.recover_running_mission(mission_id)
    return store, mission_id


def _mission_tool(tmp_path, user_request):
    store, mission_id = _interrupted_mission(tmp_path)
    registry = ToolRegistry()
    register_mission_tools(registry, store, user_request=user_request)
    return store, mission_id, registry


def test_recovery_tool_requires_explicit_recovery_intent_and_exact_id(tmp_path):
    store, mission_id, registry = _mission_tool(tmp_path, "Please continue the work.")
    with pytest.raises(MissionPlanError, match="explicitly request"):
        registry.call("mission.recover_interrupted", {"mission_id": mission_id},
                      autonomy_level=2)
    assert store.get(mission_id)["status"] == "PAUSED"


@pytest.mark.parametrize("user_request_text", [
    "Do not recover mission 1.",
    "Never resume mission 1.",
    "Avoid recovery for mission 1.",
    "Without recovery, leave mission 1 paused.",
])
def test_recovery_tool_rejects_negated_intent(tmp_path, user_request_text):
    store, mission_id, registry = _mission_tool(tmp_path, user_request_text)
    with pytest.raises(MissionPlanError, match="does not authorize"):
        registry.call("mission.recover_interrupted", {"mission_id": mission_id},
                      autonomy_level=2)
    assert store.get(mission_id)["status"] == "PAUSED"


def test_recovery_tool_requires_exact_mission_id_not_numeric_substring(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    registry = ToolRegistry()
    register_mission_tools(
        registry, store, user_request=f"Recover mission {mission_id}abc."
    )
    with pytest.raises(MissionPlanError, match="exact mission ID"):
        registry.call("mission.recover_interrupted", {"mission_id": mission_id},
                      autonomy_level=2)
    assert store.get(mission_id)["status"] == "RUNNING"


def test_recovery_tool_accepts_explicit_exact_mission_id(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    registry = ToolRegistry()
    register_mission_tools(registry, store, user_request=f"Recover mission {mission_id}.")
    result = registry.call("mission.recover_interrupted", {"mission_id": mission_id},
                           autonomy_level=2)
    assert result["status"] == "success"
    assert result["result"]["status"] == "PAUSED"
    assert result["result"]["interrupted_steps"] == ["first"]


def test_recovery_tool_still_obeys_permission_gate(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    registry = ToolRegistry()
    register_mission_tools(registry, store, user_request=f"Recover mission {mission_id}.")
    result = registry.call("mission.recover_interrupted", {"mission_id": mission_id},
                           autonomy_level=1)
    assert result["status"] == "approval_required" or result["status"] == "denied"
    assert store.get(mission_id)["status"] == "RUNNING"


def test_retry_tool_requires_exact_mission_id_in_original_request(tmp_path):
    store, mission_id, registry = _mission_tool(tmp_path, "Retry first.")
    with pytest.raises(MissionPlanError, match="exact mission ID"):
        registry.call("mission.retry_interrupted_step",
                      {"mission_id": mission_id, "step_id": "first"},
                      autonomy_level=2)
    assert store.list_step_runs(mission_id)[0]["status"] == "INTERRUPTED"


def test_retry_tool_rejects_mission_id_embedded_in_identifier(tmp_path):
    store, mission_id = _interrupted_mission(tmp_path)
    registry = ToolRegistry()
    register_mission_tools(
        registry, store, user_request=f"Retry first for mission {mission_id}abc."
    )
    with pytest.raises(MissionPlanError, match="exact mission ID"):
        registry.call("mission.retry_interrupted_step",
                      {"mission_id": mission_id, "step_id": "first"},
                      autonomy_level=2)
    assert store.list_step_runs(mission_id)[0]["status"] == "INTERRUPTED"


def test_retry_tool_requires_payload_mission_id_to_match_user_request(tmp_path):
    store, mission_id = _interrupted_mission(tmp_path)
    registry = ToolRegistry()
    register_mission_tools(
        registry, store, user_request=f"Retry first for mission {mission_id}."
    )
    with pytest.raises(MissionPlanError, match="exact mission ID"):
        registry.call("mission.retry_interrupted_step",
                      {"mission_id": mission_id + 1, "step_id": "first"},
                      autonomy_level=2)
    assert store.list_step_runs(mission_id)[0]["status"] == "INTERRUPTED"


def test_retry_tool_accepts_explicit_exact_mission_and_step_ids(tmp_path):
    store, mission_id = _interrupted_mission(tmp_path)
    registry = ToolRegistry()
    register_mission_tools(
        registry, store,
        user_request=f"Retry step first in mission {mission_id}.",
    )
    result = registry.call(
        "mission.retry_interrupted_step",
        {"mission_id": mission_id, "step_id": "first"},
        autonomy_level=2,
    )
    assert result["status"] == "success"
    assert store.list_step_runs(mission_id)[0]["status"] == "PENDING"



def test_interrupted_step_retry_is_rejected_until_mission_is_paused(tmp_path):
    store, mission_id = running_mission(tmp_path)
    store.record_step_started(mission_id, "first")
    store.record_step_interrupted(mission_id, "first")
    with pytest.raises(InvalidMissionTransition, match="PAUSED"):
        store.reset_interrupted_step(mission_id, "first")
    assert store.list_step_runs(mission_id)[0]["status"] == "INTERRUPTED"
    assert store.get(mission_id)["status"] == "RUNNING"


def test_running_mission_cancellation_is_deferred_until_step_finishes(tmp_path):
    from threading import Event, Thread

    store = MissionStore(tmp_path / "cancel-running.sqlite")
    plan = {"steps": [
        {"id": "first", "title": "First", "specialist": "research",
         "capability": "research.lookup", "input": {"query": "one"}},
        {"id": "second", "title": "Second", "specialist": "research",
         "capability": "research.lookup", "input": {"query": "two"},
         "depends_on": ["first"]},
    ]}
    mission_id = store.create("Cancel safely", plan=plan)
    entered, release = Event(), Event()
    calls = []

    def handler(capability, payload):
        calls.append(payload["query"])
        if payload["query"] == "one":
            entered.set()
            assert release.wait(5)
        return {"query": payload["query"]}

    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"}, handler)
    runner = MissionRunner(store, registry)
    results = []
    worker = Thread(target=lambda: results.append(runner.run(mission_id)))
    worker.start()
    assert entered.wait(5)
    assert store.request_cancel(mission_id) is True
    release.set()
    worker.join(5)

    assert not worker.is_alive()
    assert results[0]["status"] == "CANCELLED"
    assert store.get(mission_id)["status"] == "CANCELLED"
    saved = {item["step_id"]: item for item in store.list_step_runs(mission_id)}
    assert saved["first"]["status"] == "COMPLETED"
    assert saved["first"]["result"] == {"query": "one"}
    assert saved["second"]["status"] == "PENDING"
    assert calls == ["one"]


def test_queued_mission_can_be_cancelled_without_dispatch(tmp_path):
    store = MissionStore(tmp_path / "cancel-queued.sqlite")
    mission_id = store.create("Cancel queued", plan={
        "steps": [{"id": "first", "title": "First", "specialist": "research",
                   "capability": "research.lookup", "input": {}}]
    })
    assert store.request_cancel(mission_id) is True
    assert store.get(mission_id)["status"] == "CANCELLED"
    assert store.request_cancel(mission_id) is False
    assert store.get(mission_id)["status"] == "CANCELLED"


def test_cancel_request_during_last_step_wins_over_completion(tmp_path):
    from threading import Event, Thread

    store = MissionStore(tmp_path / "cancel-last.sqlite")
    mission_id = store.create("Cancel final step", plan={
        "steps": [{"id": "only", "title": "Only", "specialist": "research",
                   "capability": "research.lookup", "input": {}}]
    })
    entered, release = Event(), Event()

    def handler(capability, payload):
        entered.set()
        assert release.wait(5)
        return {"ok": True}

    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"}, handler)
    results = []
    worker = Thread(target=lambda: results.append(MissionRunner(store, registry).run(mission_id)))
    worker.start()
    assert entered.wait(5)
    assert store.request_cancel(mission_id) is True
    release.set()
    worker.join(5)

    assert not worker.is_alive()
    assert results[0]["status"] == "CANCELLED"
    assert store.get(mission_id)["status"] == "CANCELLED"
    assert store.list_step_runs(mission_id)[0]["status"] == "COMPLETED"


def test_cancel_does_not_auto_retry_interrupted_side_effect(tmp_path):
    store = MissionStore(tmp_path / "cancel-interrupted.sqlite")
    mission_id = store.create("Cancel interrupted", plan={
        "steps": [{"id": "only", "title": "Only", "specialist": "research",
                   "capability": "research.lookup", "input": {}}]
    })
    store.initialize_step_runs(mission_id, store.get(mission_id)["plan"]["steps"])
    store.claim_for_run(mission_id)
    store.record_step_started(mission_id, "only")
    store.record_step_interrupted(mission_id, "only")
    store.transition(mission_id, "PAUSED")
    assert store.request_cancel(mission_id) is True
    assert store.get(mission_id)["status"] == "CANCELLED"
    assert store.list_step_runs(mission_id)[0]["status"] == "INTERRUPTED"



def test_mission_cancel_tool_requires_explicit_intent_and_exact_id(tmp_path):
    store = MissionStore(tmp_path / "cancel-tool.sqlite")
    mission_id = store.create("Cancel explicitly")
    registry = ToolRegistry()
    register_mission_tools(registry, store, user_request="Please continue the work.")
    with pytest.raises(MissionPlanError, match="explicitly request"):
        registry.call("mission.cancel", {"mission_id": mission_id}, autonomy_level=2)
    assert store.get(mission_id)["status"] == "QUEUED"


@pytest.mark.parametrize("request_text", [
    "Do not cancel mission 1.",
    "Never cancel mission 1.",
    "Avoid cancelling mission 1.",
    "Without cancellation, leave mission 1 queued.",
])
def test_mission_cancel_tool_rejects_negated_intent(tmp_path, request_text):
    store = MissionStore(tmp_path / "cancel-tool-negated.sqlite")
    mission_id = store.create("Do not cancel")
    registry = ToolRegistry()
    register_mission_tools(registry, store, user_request=request_text)
    with pytest.raises(MissionPlanError, match="does not authorize"):
        registry.call("mission.cancel", {"mission_id": mission_id}, autonomy_level=2)
    assert store.get(mission_id)["status"] == "QUEUED"


def test_mission_cancel_tool_requires_exact_mission_id(tmp_path):
    store = MissionStore(tmp_path / "cancel-tool-id.sqlite")
    mission_id = store.create("Exact cancellation")
    registry = ToolRegistry()
    register_mission_tools(
        registry, store, user_request=f"Cancel mission {mission_id}abc."
    )
    with pytest.raises(MissionPlanError, match="exact mission ID"):
        registry.call("mission.cancel", {"mission_id": mission_id}, autonomy_level=2)
    assert store.get(mission_id)["status"] == "QUEUED"


def test_mission_cancel_tool_accepts_explicit_exact_mission_id(tmp_path):
    store = MissionStore(tmp_path / "cancel-tool-accept.sqlite")
    mission_id = store.create("Cancel requested")
    registry = ToolRegistry()
    register_mission_tools(
        registry, store, user_request=f"Please cancel mission {mission_id}."
    )
    result = registry.call(
        "mission.cancel", {"mission_id": mission_id}, autonomy_level=2
    )
    assert result["status"] == "success"
    assert store.get(mission_id)["status"] == "CANCELLED"



def test_cancel_request_atomically_prevents_a_new_step_from_starting(tmp_path):
    store = MissionStore(tmp_path / "cancel-step-race.sqlite")
    plan = {"steps": [{"id": "only", "title": "Only", "specialist": "research",
                       "capability": "research.lookup", "input": {}}]}
    mission_id = store.create("Cancel before step claim", plan=plan)
    store.initialize_step_runs(mission_id, plan["steps"])
    assert store.claim_for_run(mission_id) is True
    assert store.request_cancel(mission_id) is True
    assert store.record_step_started(mission_id, "only") is None
    assert store.finalize_cancellation(mission_id)["status"] == "CANCELLED"
    assert store.list_step_runs(mission_id)[0]["status"] == "PENDING"


def test_mission_store_migrates_existing_database_for_cancel_flag(tmp_path):
    import sqlite3

    database = tmp_path / "legacy-cancel.sqlite"
    connection = sqlite3.connect(database)
    connection.execute("""
        CREATE TABLE missions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL, status TEXT NOT NULL, plan_json TEXT,
            detail TEXT, progress INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )
    """)
    connection.commit()
    connection.close()

    store = MissionStore(database)
    columns = {
        row["name"] for row in store.db.execute("PRAGMA table_info(missions)")
    }
    assert "cancel_requested" in columns
    mission_id = store.create("Migrated mission")
    assert store.is_cancel_requested(mission_id) is False



def test_cancellation_during_failed_step_preserves_failure_and_cancels_mission(tmp_path):
    from threading import Event, Thread

    store = MissionStore(tmp_path / "cancel-failed-step.sqlite")
    mission_id = store.create("Cancel failed step", plan={
        "steps": [{"id": "only", "title": "Only", "specialist": "research",
                   "capability": "research.lookup", "input": {}}]
    })
    entered, release = Event(), Event()

    def handler(capability, payload):
        entered.set()
        assert release.wait(5)
        raise RuntimeError("private failure")

    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"}, handler)
    results = []
    worker = Thread(target=lambda: results.append(MissionRunner(store, registry).run(mission_id)))
    worker.start()
    assert entered.wait(5)
    assert store.request_cancel(mission_id) is True
    release.set()
    worker.join(5)

    assert not worker.is_alive()
    assert results[0]["status"] == "CANCELLED"
    assert store.get(mission_id)["status"] == "CANCELLED"
    step = store.list_step_runs(mission_id)[0]
    assert step["status"] == "FAILED"
    assert step["error"] == "Step execution failed; details were withheld."



def test_cancel_request_wins_atomically_over_final_completion(tmp_path):
    store = MissionStore(tmp_path / "cancel-completion-race.sqlite")
    plan = {"steps": [{"id": "only", "title": "Only", "specialist": "research",
                       "capability": "research.lookup", "input": {}}]}
    mission_id = store.create("Completion cancellation race", plan=plan)
    store.initialize_step_runs(mission_id, plan["steps"])
    assert store.claim_for_run(mission_id) is True
    assert store.record_step_started(mission_id, "only") == 1
    store.record_step_finished(mission_id, "only", result={"ok": True})
    assert store.request_cancel(mission_id) is True
    final = store.transition(mission_id, "COMPLETED")
    assert final["status"] == "CANCELLED"
    assert final["progress"] == 0
    assert store.list_step_runs(mission_id)[0]["result"] == {"ok": True}



def test_pending_cancel_is_finalized_after_crash_recovery_without_retry(tmp_path):
    store = MissionStore(tmp_path / "cancel-recovery.sqlite")
    plan = {"steps": [{"id": "only", "title": "Only", "specialist": "research",
                       "capability": "research.lookup", "input": {}}]}
    mission_id = store.create("Cancel then recover", plan=plan)
    store.initialize_step_runs(mission_id, plan["steps"])
    assert store.claim_for_run(mission_id) is True
    assert store.record_step_started(mission_id, "only") == 1
    assert store.request_cancel(mission_id) is True

    recovered = store.recover_running_mission(mission_id)
    assert recovered["status"] == "PAUSED"
    assert recovered["interrupted_steps"] == ["only"]
    assert store.request_cancel(mission_id) is True

    assert store.get(mission_id)["status"] == "CANCELLED"
    assert store.list_step_runs(mission_id)[0]["status"] == "INTERRUPTED"
    assert store.list_step_runs(mission_id)[0]["attempts"] == 1

