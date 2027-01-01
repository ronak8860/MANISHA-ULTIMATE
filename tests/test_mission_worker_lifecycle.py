import sqlite3

import pytest

from manisha.core.missions import InvalidMissionTransition, MissionStore
from manisha.core.orchestration import (
    MissionRunner, SpecialistRegistry, register_mission_tools,
)
from manisha.core.tool_registry import ToolRegistry


def _running_mission(store):
    mission_id = store.create("Worker lifecycle")
    assert store.claim_for_run(
        mission_id, worker_id="worker-alpha", now="2026-12-31T10:00:00+00:00"
    ) is True
    return mission_id


def test_claim_persists_worker_identity_and_initial_heartbeat(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Worker identity")

    assert store.claim_for_run(
        mission_id, worker_id="worker-alpha", now="2026-12-31T10:00:00+00:00"
    ) is True

    status = store.get_worker_status(
        mission_id, now="2026-12-31T10:00:30+00:00", stale_after_seconds=60
    )
    assert status["worker_id"] == "worker-alpha"
    assert status["started_at"] == status["heartbeat_at"]
    assert status["state"] == "active"
    assert status["stale"] is False


def test_heartbeat_is_owner_checked_and_updates_timestamp(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _running_mission(store)

    with pytest.raises(InvalidMissionTransition):
        store.heartbeat(mission_id, "worker-other", now="2026-12-31T10:00:10+00:00")

    result = store.heartbeat(
        mission_id, "worker-alpha", now="2026-12-31T10:00:10+00:00"
    )
    assert result["heartbeat_at"] == "2026-12-31T10:00:10+00:00"
    assert store.get_worker_status(
        mission_id, now="2026-12-31T10:00:20+00:00", stale_after_seconds=30
    )["stale"] is False


def test_stale_worker_is_diagnostic_only_and_never_reclaimed(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _running_mission(store)

    status = store.get_worker_status(
        mission_id, now="2026-12-31T10:02:00+00:00", stale_after_seconds=30
    )

    assert status["state"] == "stale"
    assert status["stale"] is True
    assert status["worker_id"] == "worker-alpha"
    assert store.get(mission_id)["status"] == "RUNNING"
    assert store.claim_for_run(mission_id, worker_id="worker-beta") is False
    assert store.get(mission_id)["status"] == "RUNNING"


def test_old_worker_cannot_recover_a_new_workers_claim(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _running_mission(store)

    store.recover_running_mission(mission_id)
    assert store.claim_for_run(mission_id, worker_id="worker-beta") is True

    with pytest.raises(InvalidMissionTransition, match="no longer owns"):
        store.recover_running_mission(
            mission_id, expected_worker_id="worker-alpha"
        )

    status = store.get_worker_status(mission_id)
    assert status["state"] == "active"
    assert status["worker_id"] == "worker-beta"
    assert store.get(mission_id)["status"] == "RUNNING"


def test_previous_worker_cannot_write_step_progress_or_transition_after_reclaim(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    steps = [{
        "id": "one", "title": "One", "specialist": "worker",
        "capability": "worker.run", "input": {},
    }]
    mission_id = store.create("Worker fencing", plan={"steps": steps})
    store.initialize_step_runs(mission_id, steps)
    assert store.claim_for_run(mission_id, worker_id="worker-alpha") is True
    store.record_step_started(mission_id, "one", worker_id="worker-alpha")

    store.recover_running_mission(mission_id)
    store.reset_interrupted_step(mission_id, "one")
    assert store.claim_for_run(mission_id, worker_id="worker-beta") is True
    with pytest.raises(InvalidMissionTransition, match="does not own"):
        store.record_step_started(mission_id, "one", worker_id="worker-alpha")
    store.record_step_started(mission_id, "one", worker_id="worker-beta")

    with pytest.raises(InvalidMissionTransition, match="does not own"):
        store.record_step_finished(
            mission_id, "one", result={"old": True}, worker_id="worker-alpha"
        )
    with pytest.raises(InvalidMissionTransition, match="does not own"):
        store.record_step_interrupted(mission_id, "one", worker_id="worker-alpha")
    with pytest.raises(InvalidMissionTransition, match="does not own"):
        store.update_progress(
            mission_id, 50, worker_id="worker-alpha"
        )
    with pytest.raises(InvalidMissionTransition, match="does not own"):
        store.transition(
            mission_id, "PAUSED", expected_worker_id="worker-alpha"
        )

    assert store.list_step_runs(mission_id)[0]["status"] == "RUNNING"
    assert store.get(mission_id)["status"] == "RUNNING"
    assert store.get_worker_status(mission_id)["worker_id"] == "worker-beta"


@pytest.mark.parametrize("worker_id", ["", "  ", "x" * 129, None, 7, True])
def test_claim_rejects_invalid_worker_identity_before_state_change(tmp_path, worker_id):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Invalid worker")

    with pytest.raises(ValueError):
        store.claim_for_run(mission_id, worker_id=worker_id)

    assert store.get(mission_id)["status"] == "QUEUED"


def test_worker_status_validates_staleness_window_and_unknown_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Validation")

    for invalid in [0, -1, 86401, True, 1.5, "30", None]:
        with pytest.raises(ValueError):
            store.get_worker_status(mission_id, stale_after_seconds=invalid)

    with pytest.raises(KeyError):
        store.get_worker_status(999)


def test_runner_claims_a_unique_worker_and_refreshes_heartbeat(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Runner heartbeat", plan={"steps": [{
        "id": "one", "title": "One", "specialist": "worker",
        "capability": "worker.run", "input": {},
    }]})
    specialists = SpecialistRegistry()
    specialists.register("worker", {"worker.run"}, lambda capability, payload: {"ok": True})

    result = MissionRunner(store, specialists).run(mission_id)

    assert result["status"] == "COMPLETED"
    status = store.get_worker_status(mission_id)
    assert status["worker_id"]
    assert len(status["worker_id"]) == 32
    assert status["started_at"]
    assert status["heartbeat_at"]
    assert status["state"] == "inactive"


def test_worker_status_tool_is_read_only_and_does_not_recover_stale_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = _running_mission(store)
    registry = ToolRegistry()
    register_mission_tools(registry, store)

    result = registry.call(
        "mission.worker_status",
        {"mission_id": mission_id, "stale_after_seconds": 30},
        autonomy_level=2,
    )

    assert result["status"] == "success"
    assert result["result"]["worker_id"] == "worker-alpha"
    spec = next(item for item in registry.describe()
                if item["name"] == "mission.worker_status")
    assert spec["action"]["kind"] == "read"
    assert store.get(mission_id)["status"] == "RUNNING"


def test_existing_mission_database_receives_worker_columns_additively(tmp_path):
    database = tmp_path / "legacy-missions.sqlite"
    connection = sqlite3.connect(database)
    connection.execute("""
        CREATE TABLE missions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            status TEXT NOT NULL,
            plan_json TEXT,
            detail TEXT,
            progress INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            scheduled_at TEXT,
            cancel_requested INTEGER NOT NULL DEFAULT 0
        )
    """)
    connection.execute(
        "INSERT INTO missions(title,status,created_at,updated_at) "
        "VALUES('Legacy mission','QUEUED','2026-12-31T10:00:00+00:00',"
        "'2026-12-31T10:00:00+00:00')"
    )
    connection.commit()
    connection.close()

    store = MissionStore(database)
    columns = {
        row["name"] for row in store.db.execute("PRAGMA table_info(missions)")
    }

    assert {"worker_id", "worker_started_at", "worker_heartbeat_at"} <= columns
    assert store.get(1)["status"] == "QUEUED"
