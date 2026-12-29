import pytest

from manisha.core.missions import MissionStore, InvalidMissionTransition


def test_create_mission_starts_queued_and_preserves_plan(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("  Prepare dispatch report  ", plan={"steps": ["load", "check"]})
    mission = store.get(mission_id)
    assert mission["title"] == "Prepare dispatch report"
    assert mission["status"] == "QUEUED"
    assert mission["plan"] == {"steps": ["load", "check"]}


def test_mission_requires_nonblank_title(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError):
        store.create("  ")


def test_valid_transition_updates_state_and_reason(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Check inventory")
    store.transition(mission_id, "PLANNED", expected_status="QUEUED")
    result = store.transition(mission_id, "RUNNING", expected_status="PLANNED")
    assert result["status"] == "RUNNING"
    completed = store.transition(mission_id, "COMPLETED", reason="All checks passed")
    assert completed["detail"] == "All checks passed"


def test_invalid_transition_is_rejected(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Check inventory")
    with pytest.raises(InvalidMissionTransition):
        store.transition(mission_id, "COMPLETED")


def test_stale_expected_status_is_rejected(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Check inventory")
    with pytest.raises(InvalidMissionTransition, match="expected status"):
        store.transition(mission_id, "PLANNED", expected_status="RUNNING")


def test_completed_mission_is_terminal(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Check inventory")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.transition(mission_id, "COMPLETED")
    with pytest.raises(InvalidMissionTransition):
        store.transition(mission_id, "RUNNING")


def test_rejects_non_string_target_status(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Check inventory")
    with pytest.raises(InvalidMissionTransition):
        store.transition(mission_id, [])
