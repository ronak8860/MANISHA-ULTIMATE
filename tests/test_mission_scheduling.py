from datetime import datetime, timedelta, timezone

import pytest

from manisha.core.missions import InvalidMissionTransition, MissionStore


def test_scheduled_mission_is_hidden_until_its_due_time(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    now = datetime(2027, 1, 1, 10, tzinfo=timezone.utc)
    mission_id = store.create(
        "Scheduled work", scheduled_at=(now + timedelta(minutes=30)).isoformat()
    )

    assert store.list_due_missions(now=now) == []
    due = store.list_due_missions(now=now + timedelta(minutes=30))
    assert [item["id"] for item in due] == [mission_id]
    assert due[0]["scheduled_at"] == "2027-01-01T10:30:00+00:00"


def test_immediate_and_due_missions_are_returned_in_due_order(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    now = datetime(2027, 1, 1, 10, tzinfo=timezone.utc)
    later = store.create("Later", scheduled_at=(now + timedelta(hours=1)).isoformat())
    immediate = store.create("Immediate")
    earlier = store.create("Earlier", scheduled_at=(now - timedelta(minutes=1)).isoformat())

    due = store.list_due_missions(now=now)
    assert [item["id"] for item in due] == [immediate, earlier]
    assert later not in [item["id"] for item in due]


@pytest.mark.parametrize("value", [
    "2027-01-01T10:00:00", "not-a-date", "", 123, True,
])
def test_schedule_rejects_invalid_or_timezone_naive_values(tmp_path, value):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError, match="timezone-aware ISO"):
        store.create("Invalid schedule", scheduled_at=value)


def test_reschedule_changes_only_queued_missions_and_records_event(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Move scheduled task")
    new_time = "2027-01-01T12:00:00+05:30"

    updated = store.reschedule(mission_id, new_time)
    assert updated["scheduled_at"] == "2027-01-01T06:30:00+00:00"
    assert store.list_events(mission_id)[-1]["event_type"] == "rescheduled"

    store.transition(mission_id, "PLANNED")
    with pytest.raises(InvalidMissionTransition, match="QUEUED"):
        store.reschedule(mission_id, "2027-01-01T13:00:00+00:00")


def test_due_mission_query_validates_time_and_limit(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError, match="timezone-aware"):
        store.list_due_missions(now="2027-01-01T10:00:00")
    with pytest.raises(ValueError, match="limit"):
        store.list_due_missions(limit=0)


def test_interrupted_step_retry_has_a_bounded_attempt_budget(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Bound retries")
    store.initialize_step_runs(mission_id, [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")

    for attempt in range(3):
        store.record_step_started(mission_id, "step")
        store.record_step_interrupted(mission_id, "step")
        store.transition(mission_id, "PAUSED")
        if attempt < 2:
            store.reset_interrupted_step(mission_id, "step")
            store.transition(mission_id, "RUNNING")

    with pytest.raises(ValueError, match="attempt limit"):
        store.reset_interrupted_step(mission_id, "step")
    assert store.list_step_runs(mission_id)[0]["attempts"] == 3


def test_runner_does_not_start_a_mission_before_its_scheduled_time(tmp_path):
    from manisha.core.orchestration import MissionRunner, SpecialistRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    future = datetime.now(timezone.utc) + timedelta(days=1)
    mission_id = store.create(
        "Do not run early",
        plan={"steps": [{
            "id": "step", "title": "Step", "specialist": "research",
            "capability": "research.lookup", "input": {},
        }]},
        scheduled_at=future.isoformat(),
    )
    calls = []
    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"},
                      lambda capability, payload: calls.append(payload))
    result = MissionRunner(store, registry).run(mission_id)

    assert result["status"] == "SCHEDULED"
    assert result["scheduled_at"] == store.get(mission_id)["scheduled_at"]
    assert store.get(mission_id)["status"] == "QUEUED"
    assert calls == []


def test_mission_create_tool_accepts_optional_schedule_and_due_queue_tool(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    registry = ToolRegistry()
    register_mission_tools(registry, store)

    created = registry.call("mission.create", {
        "title": "Schedule from assistant",
        "scheduled_at": "2027-01-01T10:00:00+00:00",
        "plan": {"steps": [{
            "id": "step", "title": "Step", "specialist": "research",
            "capability": "research.lookup", "input": {},
        }]},
    }, autonomy_level=2)
    assert created["status"] == "success"
    mission_id = created["result"]["mission_id"]
    assert store.get(mission_id)["scheduled_at"] == "2027-01-01T10:00:00+00:00"

    listed = registry.call("mission.list_due", {}, autonomy_level=2)
    assert listed["status"] == "success"
    assert isinstance(listed["result"]["missions"], list)


def test_failed_step_cannot_exceed_the_same_attempt_budget(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Bound failed retries")
    store.initialize_step_runs(mission_id, [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")

    for _ in range(3):
        store.record_step_started(mission_id, "step")
        store.record_step_finished(mission_id, "step", error="Temporary failure")

    with pytest.raises(ValueError, match="attempt limit"):
        store.record_step_started(mission_id, "step")
    assert store.list_step_runs(mission_id)[0]["attempts"] == 3


def test_existing_mission_database_migrates_scheduled_at_column(tmp_path):
    import sqlite3

    path = tmp_path / "legacy-scheduled.sqlite"
    store = MissionStore(path)
    mission_id = store.create("Legacy mission")
    store.close()

    with sqlite3.connect(path) as connection:
        connection.execute("DROP INDEX idx_missions_status_scheduled")
        connection.execute("ALTER TABLE missions DROP COLUMN scheduled_at")

    migrated = MissionStore(path)
    assert migrated.get(mission_id)["scheduled_at"] is None
    assert migrated.is_due(mission_id) is True


def test_scheduler_processes_due_missions_in_a_bounded_batch(tmp_path):
    from manisha.core.orchestration import MissionRunner, MissionScheduler, SpecialistRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    plan = {"steps": [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }]}
    first = store.create("First due", plan=plan)
    second = store.create("Second due", plan=plan)
    calls = []
    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"},
                      lambda capability, payload: calls.append(1) or {"ok": True})

    results = MissionScheduler(store, MissionRunner(store, registry)).run_due(limit=2)

    assert results["processed"] == 2
    assert [item["mission_id"] for item in results["results"]] == [first, second]
    assert [item["status"] for item in results["results"]] == ["COMPLETED", "COMPLETED"]
    assert len(calls) == 2


def test_scheduler_stops_before_dispatch_when_safety_guard_is_active(tmp_path):
    from manisha.core.orchestration import MissionRunner, MissionScheduler, SpecialistRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    plan = {"steps": [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }]}
    mission_id = store.create("Do not dispatch", plan=plan)
    calls = []
    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"},
                      lambda capability, payload: calls.append(1))
    scheduler = MissionScheduler(store, MissionRunner(store, registry))

    result = scheduler.run_due(should_stop=lambda: True)

    assert result["status"] == "PAUSED"
    assert result["processed"] == 0
    assert store.get(mission_id)["status"] == "QUEUED"
    assert calls == []


def test_scheduler_rejects_unbounded_batch_size(tmp_path):
    from manisha.core.orchestration import MissionRunner, MissionScheduler, SpecialistRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    scheduler = MissionScheduler(store, MissionRunner(store, SpecialistRegistry()))
    for limit in [0, 21, True, 1.5]:
        with pytest.raises(ValueError, match="batch limit"):
            scheduler.run_due(limit=limit)


def test_queued_mission_cannot_be_promoted_before_its_scheduled_time(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    future = datetime.now(timezone.utc) + timedelta(days=1)
    mission_id = store.create("Protect schedule boundary", scheduled_at=future.isoformat())

    with pytest.raises(InvalidMissionTransition, match="scheduled"):
        store.transition(mission_id, "PLANNED")

    assert store.get(mission_id)["status"] == "QUEUED"


def test_scheduler_tool_obeys_emergency_stop_context(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    plan = {"steps": [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }]}
    mission_id = store.create("Emergency stop queued task", plan=plan)
    registry = ToolRegistry()
    register_mission_tools(
        registry, store,
        permission_context=lambda: {"emergency_stopped": True, "task_active": True},
    )

    result = registry.call("mission.run_due", {"limit": 5}, autonomy_level=2)

    assert result["status"] == "success"
    assert result["result"]["status"] == "PAUSED"
    assert store.get(mission_id)["status"] == "QUEUED"


def test_scheduler_isolates_invalid_mission_and_continues_the_batch(tmp_path):
    from manisha.core.orchestration import MissionRunner, MissionScheduler, SpecialistRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    invalid = store.create("Invalid plan", plan={"steps": []})
    valid = store.create("Valid plan", plan={"steps": [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }]})
    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"},
                      lambda capability, payload: {"ok": True})
    result = MissionScheduler(store, MissionRunner(store, registry)).run_due(limit=2)

    assert result["processed"] == 2
    assert result["results"] == [
        {"mission_id": invalid, "status": "ERROR"},
        {"mission_id": valid, "status": "COMPLETED"},
    ]


def test_due_queue_tool_returns_metadata_without_raw_plan_payload(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    store.create("Do not expose raw plan", plan={"steps": [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {"private_note": "internal"},
    }]})
    registry = ToolRegistry()
    register_mission_tools(registry, store)

    result = registry.call("mission.list_due", {}, autonomy_level=2)
    mission = result["result"]["missions"][0]
    assert mission["title"] == "Do not expose raw plan"
    assert "plan" not in mission
    assert "private_note" not in str(mission)


def test_scheduler_reports_per_status_outcome_counts(tmp_path):
    from manisha.core.orchestration import MissionRunner, MissionScheduler, SpecialistRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    invalid = store.create("Invalid", plan={"steps": []})
    completed = store.create("Completed", plan={"steps": [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }]})
    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"},
                      lambda capability, payload: {"ok": True})

    result = MissionScheduler(store, MissionRunner(store, registry)).run_due(limit=2)

    assert result["processed"] == 2
    assert result["outcome_counts"] == {"COMPLETED": 1, "ERROR": 1}
    assert result["failed"] == 1
    assert result["completed"] == 1
    assert result["stop_reason"] is None


def test_scheduler_reports_emergency_stop_without_dispatching(tmp_path):
    from manisha.core.orchestration import MissionRunner, MissionScheduler, SpecialistRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    store.create("Queued")
    scheduler = MissionScheduler(store, MissionRunner(store, SpecialistRegistry()))

    result = scheduler.run_due(should_stop=lambda: True)

    assert result == {
        "status": "PAUSED", "processed": 0, "results": [],
        "outcome_counts": {}, "completed": 0, "failed": 0,
        "stop_reason": "stop_requested",
    }


def test_scheduler_fails_closed_and_reports_guard_error(tmp_path):
    from manisha.core.orchestration import MissionRunner, MissionScheduler, SpecialistRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    store.create("Queued")

    def broken_guard():
        raise RuntimeError("private internal detail")

    result = MissionScheduler(
        store, MissionRunner(store, SpecialistRegistry())
    ).run_due(should_stop=broken_guard)

    assert result["status"] == "PAUSED"
    assert result["processed"] == 0
    assert result["stop_reason"] == "stop_guard_error"
    assert "private internal detail" not in repr(result)


def test_scheduler_reports_stop_after_partial_batch(tmp_path):
    from manisha.core.orchestration import MissionRunner, MissionScheduler, SpecialistRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    for index in range(2):
        store.create(f"Invalid {index}", plan={"steps": []})
    checks = {"count": 0}

    def stop_after_first_check():
        checks["count"] += 1
        return checks["count"] >= 3

    result = MissionScheduler(
        store, MissionRunner(store, SpecialistRegistry())
    ).run_due(limit=2, should_stop=stop_after_first_check)

    assert result["processed"] == 1
    assert result["stop_reason"] == "stop_requested"
    assert result["failed"] == 1
