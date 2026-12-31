import pytest

from manisha.core.missions import InvalidMissionTransition, MissionStore


def _running_mission(store):
    mission_id = store.create("Worker lifecycle")
    assert store.claim_for_run(mission_id, worker_id="worker-alpha") is True
    return mission_id


def test_claim_persists_worker_identity_and_initial_heartbeat(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Worker identity")

    assert store.claim_for_run(mission_id, worker_id="worker-alpha") is True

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
