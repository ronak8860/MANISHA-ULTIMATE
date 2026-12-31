import pytest

from manisha.core.missions import MissionStore


def _mission_with_steps(store, title="Observed mission"):
    mission_id = store.create(title, plan={"steps": [
        {"id": "one", "title": "One", "specialist": "worker",
         "capability": "worker.run", "input": {"private": "do-not-expose"}},
        {"id": "two", "title": "Two", "specialist": "worker",
         "capability": "worker.run", "input": {}},
    ]})
    store.initialize_step_runs(mission_id, store.get(mission_id)["plan"]["steps"])
    return mission_id


def test_event_page_returns_oldest_to_newest_within_latest_page(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Timeline")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.update_progress(mission_id, 10)
    store.update_progress(mission_id, 20)

    page = store.list_event_page(mission_id, limit=2)

    assert [event["event_type"] for event in page["events"]] == ["progress", "progress"]
    assert page["events"][0]["progress"] == 10
    assert page["events"][1]["progress"] == 20
    assert page["has_more"] is True
    assert page["next_before_id"] == page["events"][0]["id"]


def test_event_page_cursor_walks_back_without_duplicates_or_gaps(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Cursor")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.update_progress(mission_id, 10)
    store.update_progress(mission_id, 20)
    store.update_progress(mission_id, 30)

    pages = []
    cursor = None
    while True:
        page = store.list_event_page(mission_id, before_id=cursor, limit=2)
        pages.append(page)
        if not page["has_more"]:
            break
        cursor = page["next_before_id"]

    all_ids = [event["id"] for page in reversed(pages) for event in page["events"]]
    assert all_ids == sorted(all_ids)
    assert len(all_ids) == len(set(all_ids)) == 8
    assert pages[-1]["has_more"] is False
    assert pages[-1]["next_before_id"] is None


def test_event_page_exact_page_boundary_has_no_extra_page(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Boundary")
    page = store.list_event_page(mission_id, limit=1)
    assert len(page["events"]) == 1
    assert page["has_more"] is False
    assert page["next_before_id"] is None


def test_event_page_empty_history_returns_empty_page(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Empty")
    # A newly created mission has one creation event; use a cursor below its first ID.
    first = store.list_event_page(mission_id, limit=1)
    empty = store.list_event_page(mission_id, before_id=first["events"][0]["id"], limit=1)
    assert empty == {"events": [], "has_more": False, "next_before_id": None}


@pytest.mark.parametrize("limit", [0, -1, 201, True, 1.5, "10", None])
def test_event_page_rejects_invalid_limits(tmp_path, limit):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Invalid page")
    with pytest.raises(ValueError, match="limit"):
        store.list_event_page(mission_id, limit=limit)


@pytest.mark.parametrize("before_id", [0, -1, True, 1.5, "10", ""])
def test_event_page_rejects_invalid_cursors(tmp_path, before_id):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Invalid cursor")
    with pytest.raises(ValueError, match="cursor"):
        store.list_event_page(mission_id, before_id=before_id)


def test_event_page_rejects_unknown_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(KeyError):
        store.list_event_page(9876)


def test_event_page_contains_only_documented_audit_fields(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("No payload exposure")
    page = store.list_event_page(mission_id)
    assert set(page["events"][0]) == {
        "id", "mission_id", "event_type", "from_status",
        "to_status", "progress", "created_at",
    }


def test_step_summary_counts_empty_plan_without_inventing_steps(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("No steps")
    summary = store.get_step_summary(mission_id)
    assert summary == {
        "mission_id": mission_id,
        "step_count": 0,
        "status_counts": {
            "PENDING": 0, "RUNNING": 0, "COMPLETED": 0,
            "FAILED": 0, "INTERRUPTED": 0,
        },
        "completed": 0,
        "unfinished": 0,
        "total_attempts": 0,
    }


def test_step_summary_counts_each_persisted_status_and_attempts(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_steps(store)
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "one")
    store.record_step_finished(mission_id, "one", result={"ok": True})
    store.record_step_started(mission_id, "two")
    store.record_step_finished(mission_id, "two", error="safe failure")

    summary = store.get_step_summary(mission_id)
    assert summary["step_count"] == 2
    assert summary["status_counts"]["COMPLETED"] == 1
    assert summary["status_counts"]["FAILED"] == 1
    assert summary["completed"] == 1
    assert summary["unfinished"] == 1
    assert summary["total_attempts"] == 2


def test_step_summary_reports_running_and_interrupted_steps(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_steps(store)
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "one")
    store.record_step_interrupted(mission_id, "one")
    store.record_step_started(mission_id, "two")

    summary = store.get_step_summary(mission_id)
    assert summary["status_counts"]["INTERRUPTED"] == 1
    assert summary["status_counts"]["RUNNING"] == 1
    assert summary["unfinished"] == 2
    assert summary["total_attempts"] == 2


def test_step_summary_rejects_unknown_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(KeyError):
        store.get_step_summary(9876)


def test_execution_snapshot_exposes_metadata_but_not_plan_or_step_payload(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_steps(store, "Safe snapshot")
    snapshot = store.get_execution_snapshot(mission_id)

    assert snapshot["mission"]["id"] == mission_id
    assert snapshot["mission"]["title"] == "Safe snapshot"
    assert "plan" not in snapshot["mission"]
    assert "private" not in repr(snapshot)
    assert snapshot["step_summary"]["step_count"] == 2
    assert all("detail" not in event for event in snapshot["recent_events"])


def test_execution_snapshot_uses_bounded_recent_event_page(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Snapshot page")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    for value in range(1, 9):
        store.update_progress(mission_id, value)

    snapshot = store.get_execution_snapshot(mission_id, event_limit=3)
    assert len(snapshot["recent_events"]) == 3
    assert snapshot["events_has_more"] is True
    assert snapshot["next_event_before_id"] == snapshot["recent_events"][0]["id"]


@pytest.mark.parametrize("event_limit", [0, 501, True, "5"])
def test_execution_snapshot_rejects_invalid_event_limits(tmp_path, event_limit):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Bad snapshot limit")
    with pytest.raises(ValueError, match="limit"):
        store.get_execution_snapshot(mission_id, event_limit=event_limit)


def test_execution_snapshot_rejects_unknown_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(KeyError):
        store.get_execution_snapshot(9876)


def test_event_page_preserves_existing_list_events_contract(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Backward compatibility")
    store.transition(mission_id, "PLANNED")
    page = store.list_event_page(mission_id, limit=1)
    legacy = store.list_events(mission_id, limit=500)
    assert page["events"][0]["id"] in {event["id"] for event in legacy}
    assert legacy == sorted(legacy, key=lambda event: event["id"])


def test_step_summary_never_returns_raw_step_results_or_inputs(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_steps(store)
    summary = store.get_step_summary(mission_id)
    assert "private" not in repr(summary)
    assert "result" not in summary
    assert "input" not in summary


def test_mission_snapshot_read_tool_excludes_plan_and_step_payload(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_steps(store)
    registry = ToolRegistry()
    register_mission_tools(registry, store)

    result = registry.call(
        "mission.snapshot", {"mission_id": mission_id, "event_limit": 5},
        autonomy_level=2,
    )

    assert result["status"] == "success"
    assert result["result"]["step_summary"]["step_count"] == 2
    assert "private" not in repr(result["result"])
    assert "plan" not in result["result"]["mission"]


def test_mission_events_read_tool_supports_cursor_pagination(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Tool timeline")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    registry = ToolRegistry()
    register_mission_tools(registry, store)

    first = registry.call(
        "mission.events", {"mission_id": mission_id, "limit": 1},
        autonomy_level=2,
    )
    assert first["status"] == "success"
    assert first["result"]["has_more"] is True
    second = registry.call(
        "mission.events", {
            "mission_id": mission_id,
            "before_id": first["result"]["next_before_id"],
            "limit": 1,
        },
        autonomy_level=2,
    )
    assert second["status"] == "success"
    assert first["result"]["events"][0]["id"] != second["result"]["events"][0]["id"]


def test_mission_snapshot_read_tool_rejects_unknown_mission(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    registry = ToolRegistry()
    register_mission_tools(registry, store)
    result = registry.call(
        "mission.snapshot", {"mission_id": 9876}, autonomy_level=2,
    )
    assert result["status"] == "error"


def test_dashboard_overview_returns_zeroed_status_counts_for_empty_store(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    overview = store.get_overview()
    assert overview["total_missions"] == 0
    assert overview["due_count"] == 0
    assert overview["active_count"] == 0
    assert all(count == 0 for count in overview["status_counts"].values())
    assert overview["missions"] == []


def test_dashboard_overview_counts_all_mission_states(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    queued = store.create("Queued")
    planned = store.create("Planned")
    running = store.create("Running")
    paused = store.create("Paused")
    blocked = store.create("Blocked")
    failed = store.create("Failed")
    completed = store.create("Completed")
    store.transition(planned, "PLANNED")
    store.transition(running, "PLANNED")
    store.transition(running, "RUNNING")
    store.transition(paused, "PLANNED")
    store.transition(paused, "RUNNING")
    store.transition(paused, "PAUSED")
    store.transition(blocked, "PLANNED")
    store.transition(blocked, "BLOCKED")
    store.transition(failed, "PLANNED")
    store.transition(failed, "RUNNING")
    store.transition(failed, "FAILED")
    store.transition(completed, "PLANNED")
    store.transition(completed, "RUNNING")
    store.transition(completed, "COMPLETED")

    overview = store.get_overview()
    assert overview["total_missions"] == 7
    assert overview["status_counts"]["QUEUED"] == 1
    assert overview["status_counts"]["PLANNED"] == 1
    assert overview["status_counts"]["RUNNING"] == 0
    assert overview["status_counts"]["PAUSED"] == 1
    assert overview["status_counts"]["BLOCKED"] == 1
    assert overview["status_counts"]["FAILED"] == 1
    assert overview["status_counts"]["COMPLETED"] == 1
    assert overview["active_count"] == 3
    assert queued in [item["id"] for item in overview["missions"]]


def test_dashboard_overview_counts_due_and_future_queued_missions(tmp_path):
    from datetime import datetime, timedelta, timezone

    store = MissionStore(tmp_path / "missions.sqlite")
    now = datetime(2027, 1, 1, 10, tzinfo=timezone.utc)
    store.create("Immediate")
    store.create("Already due", scheduled_at=(now - timedelta(minutes=1)).isoformat())
    store.create("Future", scheduled_at=(now + timedelta(minutes=1)).isoformat())

    overview = store.get_overview(now=now)
    assert overview["due_count"] == 2
    assert overview["status_counts"]["QUEUED"] == 3


def test_dashboard_overview_returns_latest_missions_in_descending_id_order(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    ids = [store.create(f"Mission {index}") for index in range(4)]
    overview = store.get_overview(limit=3)
    assert [item["id"] for item in overview["missions"]] == list(reversed(ids[-3:]))


@pytest.mark.parametrize("limit", [0, -1, 101, True, 1.5, "10", None])
def test_dashboard_overview_rejects_invalid_limits(tmp_path, limit):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError, match="limit"):
        store.get_overview(limit=limit)


@pytest.mark.parametrize("now", ["2027-01-01T10:00:00", "bad-time", 123, True])
def test_dashboard_overview_rejects_invalid_current_time(tmp_path, now):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError, match="timezone-aware"):
        store.get_overview(now=now)


def test_dashboard_overview_metadata_excludes_plan_and_detail(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_steps(store, "No secret payloads")
    overview = store.get_overview()
    item = next(row for row in overview["missions"] if row["id"] == mission_id)
    assert "plan" not in item
    assert "detail" not in item
    assert "private" not in repr(item)


def test_dashboard_overview_has_fixed_status_schema(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    overview = store.get_overview()
    assert set(overview["status_counts"]) == {
        "QUEUED", "PLANNED", "AWAITING_APPROVAL", "RUNNING",
        "PAUSED", "BLOCKED", "FAILED", "COMPLETED", "CANCELLED",
    }


def test_dashboard_overview_active_count_includes_only_live_work_states(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    planned = store.create("Planned")
    awaiting = store.create("Approval")
    running = store.create("Running")
    paused = store.create("Paused")
    blocked = store.create("Blocked")
    for mission_id in (planned, awaiting, running, paused, blocked):
        store.transition(mission_id, "PLANNED")
    store.transition(awaiting, "AWAITING_APPROVAL")
    store.transition(running, "RUNNING")
    store.transition(paused, "RUNNING")
    store.transition(paused, "PAUSED")
    store.transition(blocked, "BLOCKED")

    assert store.get_overview()["active_count"] == 5


def test_dashboard_overview_returns_one_item_for_limit_of_one(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    store.create("One")
    assert store.get_overview(limit=1)["total_missions"] == 1


def test_mission_overview_tool_returns_safe_dashboard_metrics(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    _mission_with_steps(store, "Dashboard item")
    registry = ToolRegistry()
    register_mission_tools(registry, store)

    result = registry.call("mission.overview", {"limit": 5}, autonomy_level=2)

    assert result["status"] == "success"
    assert result["result"]["total_missions"] == 1
    assert result["result"]["missions"][0]["title"] == "Dashboard item"
    assert "plan" not in result["result"]["missions"][0]
    assert "private" not in repr(result["result"])


def test_mission_overview_tool_rejects_invalid_limits(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    registry = ToolRegistry()
    register_mission_tools(registry, store)
    result = registry.call("mission.overview", {"limit": 1000}, autonomy_level=2)
    assert result["status"] == "error"


def test_mission_overview_tool_is_registered_as_read_only():
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    registry = ToolRegistry()
    register_mission_tools(registry, MissionStore(":memory:"))
    descriptions = {item["name"]: item for item in registry.describe()}
    assert descriptions["mission.overview"]["action"]["kind"] == "read"
    assert descriptions["mission.snapshot"]["action"]["kind"] == "read"
    assert descriptions["mission.events"]["action"]["kind"] == "read"


def _mission_with_dependency_steps(store):
    mission_id = store.create("Dependency readiness", plan={"steps": [
        {"id": "research", "title": "Research", "specialist": "research",
         "capability": "research.lookup", "input": {"secret_payload": "never expose"}},
        {"id": "draft", "title": "Draft", "specialist": "writer",
         "capability": "writer.draft", "input": {},
         "depends_on": ["research"]},
        {"id": "audit", "title": "Audit", "specialist": "qa",
         "capability": "qa.review", "input": {}, "depends_on": ["research"]},
    ]})
    store.initialize_step_runs(mission_id, store.get(mission_id)["plan"]["steps"])
    return mission_id


def test_ready_step_summary_returns_independent_steps_without_inputs(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)

    readiness = store.get_ready_steps(mission_id)

    assert [item["step_id"] for item in readiness["ready_steps"]] == ["research"]
    assert readiness["waiting_steps"] == ["draft", "audit"]
    assert readiness["running_steps"] == []
    assert "secret_payload" not in repr(readiness)
    assert "input" not in readiness["ready_steps"][0]


def test_ready_step_summary_releases_parallel_work_after_dependency_completion(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "research")
    store.record_step_finished(mission_id, "research", result={"ok": True})

    readiness = store.get_ready_steps(mission_id)

    assert [item["step_id"] for item in readiness["ready_steps"]] == ["draft", "audit"]
    assert readiness["waiting_steps"] == []


def test_ready_step_summary_does_not_mark_running_or_completed_as_ready(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "research")

    readiness = store.get_ready_steps(mission_id)

    assert readiness["ready_steps"] == []
    assert readiness["running_steps"] == ["research"]
    assert readiness["waiting_steps"] == ["draft", "audit"]


def test_ready_step_summary_returns_empty_for_all_completed_steps(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    for step_id in ("research", "draft", "audit"):
        store.record_step_started(mission_id, step_id)
        store.record_step_finished(mission_id, step_id, result={"ok": True})

    readiness = store.get_ready_steps(mission_id)
    assert readiness["ready_steps"] == []
    assert readiness["waiting_steps"] == []
    assert readiness["running_steps"] == []


def test_ready_step_summary_rejects_unknown_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(KeyError):
        store.get_ready_steps(9876)


def test_execution_snapshot_includes_dependency_readiness_metadata(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)
    snapshot = store.get_execution_snapshot(mission_id)
    assert [item["step_id"] for item in snapshot["readiness"]["ready_steps"]] == ["research"]
    assert snapshot["readiness"]["waiting_steps"] == ["draft", "audit"]
    assert "secret_payload" not in repr(snapshot)


def test_ready_steps_tool_is_read_only_and_never_dispatches(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)
    registry = ToolRegistry()
    register_mission_tools(registry, store)

    result = registry.call(
        "mission.ready_steps", {"mission_id": mission_id}, autonomy_level=2,
    )
    assert result["status"] == "success"
    assert [item["step_id"] for item in result["result"]["ready_steps"]] == ["research"]
    assert "secret_payload" not in repr(result["result"])
    description = next(
        item for item in registry.describe() if item["name"] == "mission.ready_steps"
    )
    assert description["action"]["kind"] == "read"



def test_recovery_status_reports_safe_step_groups_without_payloads(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_steps(store, "Recovery status")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "one")
    store.record_step_finished(mission_id, "one", result={"private_result": "hidden"})
    store.record_step_started(mission_id, "two")
    store.record_step_interrupted(mission_id, "two")
    store.transition(mission_id, "PAUSED")

    status = store.get_recovery_status(mission_id)

    assert status["mission_id"] == mission_id
    assert status["mission_status"] == "PAUSED"
    assert status["recovery_state"] == "review_required"
    assert status["step_counts"]["COMPLETED"] == 1
    assert status["step_counts"]["INTERRUPTED"] == 1
    assert status["completed_steps"] == ["one"]
    assert status["interrupted_steps"] == ["two"]
    assert status["pending_steps"] == []
    assert "private_result" not in repr(status)
    assert "do-not-expose" not in repr(status)


def test_recovery_status_classifies_running_and_terminal_missions(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    running = _mission_with_steps(store, "Running recovery")
    store.transition(running, "PLANNED")
    store.transition(running, "RUNNING")
    store.record_step_started(running, "one")

    terminal = store.create("Terminal recovery")
    store.transition(terminal, "CANCELLED")

    assert store.get_recovery_status(running)["recovery_state"] == "recovery_required"
    terminal_status = store.get_recovery_status(terminal)
    assert terminal_status["recovery_state"] == "terminal"
    assert terminal_status["step_counts"]["PENDING"] == 0


def test_mission_recovery_status_tool_is_read_only_and_payload_safe(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_steps(store, "Tool recovery status")
    registry = ToolRegistry()
    register_mission_tools(registry, store)

    result = registry.call(
        "mission.recovery_status", {"mission_id": mission_id},
        autonomy_level=2,
    )

    assert result["status"] == "success"
    assert result["result"]["recovery_state"] == "ready"
    assert "do-not-expose" not in repr(result)
    spec = next(item for item in registry.describe()
                if item["name"] == "mission.recovery_status")
    assert spec["action"]["kind"] == "read"


def test_recovery_status_rejects_unknown_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(KeyError):
        store.get_recovery_status(9876)



def test_dispatch_plan_groups_only_currently_ready_independent_steps(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)

    plan = store.get_dispatch_plan(mission_id)

    assert plan["mission_id"] == mission_id
    assert plan["mission_status"] == "QUEUED"
    assert plan["ready_step_ids"] == ["research"]
    assert plan["waiting_step_ids"] == ["draft", "audit"]
    assert plan["max_workers"] == 1
    assert plan["dispatch_mode"] == "sequential"
    assert "secret_payload" not in repr(plan)
    assert "input" not in repr(plan)


def test_dispatch_plan_exposes_parallel_candidate_count_but_never_dispatches(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "research")
    store.record_step_finished(mission_id, "research", result={"ok": True})

    plan = store.get_dispatch_plan(mission_id, max_workers=3)

    assert plan["ready_step_ids"] == ["draft", "audit"]
    assert plan["ready_count"] == 2
    assert plan["max_workers"] == 3
    assert plan["dispatch_mode"] == "parallel_candidates"
    assert plan["dispatch_performed"] is False


@pytest.mark.parametrize("max_workers", [0, -1, 5, True, 1.5, "2", None])
def test_dispatch_plan_rejects_invalid_worker_limits(tmp_path, max_workers):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)
    with pytest.raises(ValueError, match="max_workers"):
        store.get_dispatch_plan(mission_id, max_workers=max_workers)


def test_dispatch_plan_never_marks_failed_or_interrupted_steps_ready(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "research")
    store.record_step_finished(mission_id, "research", error="safe failure")

    plan = store.get_dispatch_plan(mission_id, max_workers=4)

    assert plan["ready_step_ids"] == []
    assert plan["waiting_step_ids"] == ["draft", "audit"]
    assert plan["dispatch_performed"] is False


def test_dispatch_plan_tool_is_read_only_and_bounded(tmp_path):
    from manisha.core.orchestration import register_mission_tools
    from manisha.core.tool_registry import ToolRegistry

    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)
    registry = ToolRegistry()
    register_mission_tools(registry, store)

    result = registry.call(
        "mission.dispatch_plan", {"mission_id": mission_id, "max_workers": 2},
        autonomy_level=2,
    )

    assert result["status"] == "success"
    assert result["result"]["dispatch_performed"] is False
    assert result["result"]["max_workers"] == 2
    spec = next(item for item in registry.describe()
                if item["name"] == "mission.dispatch_plan")
    assert spec["action"]["kind"] == "read"



def test_execution_snapshot_includes_safe_dispatch_plan_metadata(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _mission_with_dependency_steps(store)

    snapshot = store.get_execution_snapshot(mission_id)

    assert snapshot["dispatch_plan"]["ready_step_ids"] == ["research"]
    assert snapshot["dispatch_plan"]["max_workers"] == 1
    assert snapshot["dispatch_plan"]["dispatch_performed"] is False
    assert "secret_payload" not in repr(snapshot["dispatch_plan"])
