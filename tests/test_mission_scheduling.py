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
