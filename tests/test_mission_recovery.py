import pytest

from manisha.core.missions import InvalidMissionTransition, MissionStore
from manisha.core.orchestration import MissionRunner, SpecialistRegistry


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
