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

    first = store.list_event_page(mission_id, limit=2)
    second = store.list_event_page(
        mission_id, before_id=first["next_before_id"], limit=2
    )
    all_ids = [event["id"] for event in second["events"] + first["events"]]

    assert all_ids == sorted(all_ids)
    assert len(all_ids) == len(set(all_ids)) == 4
    assert second["has_more"] is False
    assert second["next_before_id"] is None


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
