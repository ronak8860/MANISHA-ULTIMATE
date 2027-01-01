import math

import pytest

from manisha.core.missions import MissionStore


def step(step_id="step", **overrides):
    value = {
        "id": step_id,
        "title": "Run a safe step",
        "specialist": "research",
        "capability": "research.lookup",
        "input": {"topic": "dispatch"},
    }
    value.update(overrides)
    return value


@pytest.mark.parametrize("mission_id", [0, -1, True, 1.5, "1", None])
def test_get_rejects_invalid_mission_ids(tmp_path, mission_id):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises((TypeError, ValueError)):
        store.get(mission_id)


@pytest.mark.parametrize("mission_id", [0, -1, True, 1.5, "1", None])
def test_list_events_rejects_invalid_mission_ids(tmp_path, mission_id):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises((TypeError, ValueError)):
        store.list_events(mission_id)


@pytest.mark.parametrize("mission_id", [0, -1, True, 1.5, "1", None])
def test_step_listing_rejects_invalid_mission_ids(tmp_path, mission_id):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises((TypeError, ValueError)):
        store.list_step_runs(mission_id)


@pytest.mark.parametrize("steps", [None, {}, [], [step(), step()], [step("bad id")]])
def test_step_initialization_rejects_invalid_or_duplicate_definitions(tmp_path, steps):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Validate steps")
    with pytest.raises((TypeError, ValueError)):
        store.initialize_step_runs(mission_id, steps)


def test_step_initialization_rejects_non_json_and_non_finite_input_atomically(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Validate JSON")
    with pytest.raises(ValueError):
        store.initialize_step_runs(mission_id, [step("one"), step("two", input={"bad": object()})])
    assert store.list_step_runs(mission_id) == []
    with pytest.raises(ValueError):
        store.initialize_step_runs(mission_id, [step(input={"bad": math.nan})])
    assert store.list_step_runs(mission_id) == []


def test_step_initialization_enforces_input_size_limit(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Bound persisted input")
    with pytest.raises(ValueError, match="size"):
        store.initialize_step_runs(mission_id, [step(input={"text": "x" * 20_000})])
    assert store.list_step_runs(mission_id) == []


def test_step_cannot_be_started_twice_while_running(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prevent duplicate execution")
    store.initialize_step_runs(mission_id, [step()])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    assert store.record_step_started(mission_id, "step") == 1
    with pytest.raises(ValueError, match="already running"):
        store.record_step_started(mission_id, "step")
    saved = store.list_step_runs(mission_id)[0]
    assert saved["attempts"] == 1
    assert saved["status"] == "RUNNING"


def test_interrupted_step_requires_explicit_reset_before_start(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prevent blind retry")
    store.initialize_step_runs(mission_id, [step()])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "step")
    store.record_step_interrupted(mission_id, "step")
    with pytest.raises(ValueError, match="explicit retry"):
        store.record_step_started(mission_id, "step")
    assert store.list_step_runs(mission_id)[0]["attempts"] == 1


def test_failed_step_can_be_retried_after_mission_recovery(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Retry a failed step")
    store.initialize_step_runs(mission_id, [step()])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "step")
    store.record_step_finished(mission_id, "step", error="provider unavailable")
    assert store.record_step_started(mission_id, "step") == 2


def test_completed_step_start_is_idempotent_without_incrementing_attempts(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Keep completed step immutable")
    store.initialize_step_runs(mission_id, [step()])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "step")
    store.record_step_finished(mission_id, "step", result={"ok": True})
    assert store.record_step_started(mission_id, "step") == 1
    assert store.list_step_runs(mission_id)[0]["status"] == "COMPLETED"


@pytest.mark.parametrize("value", [object(), math.nan, math.inf, -math.inf])
def test_step_result_rejects_non_json_or_non_finite_values(tmp_path, value):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Strict result serialization")
    store.initialize_step_runs(mission_id, [step()])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "step")
    with pytest.raises(ValueError, match="JSON"):
        store.record_step_finished(mission_id, "step", result={"value": value})
    assert store.list_step_runs(mission_id)[0]["status"] == "RUNNING"


def test_step_error_must_be_nonblank_bounded_text(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Bound errors")
    store.initialize_step_runs(mission_id, [step()])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "step")
    with pytest.raises(ValueError):
        store.record_step_finished(mission_id, "step", error=" ")
    with pytest.raises(ValueError):
        store.record_step_finished(mission_id, "step", error="x" * 2001)
    assert store.list_step_runs(mission_id)[0]["status"] == "RUNNING"


def test_progress_detail_is_bounded(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Bound progress details")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    with pytest.raises(ValueError, match="1000"):
        store.update_progress(mission_id, 10, detail="x" * 1001)


def test_transition_reason_is_bounded(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Bound transition reasons")
    with pytest.raises(ValueError, match="1000"):
        store.transition(mission_id, "PLANNED", reason="x" * 1001)
    assert store.get(mission_id)["status"] == "QUEUED"


def test_transition_rejects_invalid_expected_status_type(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Validate expected status")
    with pytest.raises(ValueError):
        store.transition(mission_id, "PLANNED", expected_status=[])
    assert store.get(mission_id)["status"] == "QUEUED"


def test_create_rejects_non_json_and_non_finite_plan_atomically(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError):
        store.create("Invalid plan", plan={"value": object()})
    with pytest.raises(ValueError):
        store.create("Non-finite plan", plan={"value": math.nan})
    assert store.list() == []


def test_step_identifiers_are_validated_before_database_access(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Validate step identifiers")
    store.initialize_step_runs(mission_id, [step()])
    for invalid in ["", "  ", "x" * 65, None, 7]:
        with pytest.raises((TypeError, ValueError)):
            store.record_step_started(mission_id, invalid)
    assert store.list_step_runs(mission_id)[0]["attempts"] == 0


def test_step_finish_requires_exactly_one_valid_outcome(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Validate step outcome")
    store.initialize_step_runs(mission_id, [step()])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "step")
    with pytest.raises(ValueError):
        store.record_step_finished(mission_id, "step")
    with pytest.raises(ValueError):
        store.record_step_finished(mission_id, "step", result={"ok": True}, error="failed")
    assert store.list_step_runs(mission_id)[0]["status"] == "RUNNING"
