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


def test_mission_records_append_only_activity_history(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prepare dispatch report")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING", reason="Execution started")
    events = store.list_events(mission_id)
    assert [event["event_type"] for event in events] == ["created", "status_changed", "status_changed"]
    assert events[-1]["detail"] == "Execution started"
    assert events[-1]["from_status"] == "PLANNED"
    assert events[-1]["to_status"] == "RUNNING"


def test_running_mission_progress_is_persisted_and_visible(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prepare dispatch report")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    mission = store.update_progress(mission_id, 45, detail="Collecting source files")
    assert mission["progress"] == 45
    assert mission["detail"] == "Collecting source files"
    assert store.get(mission_id)["progress"] == 45
    assert store.list_events(mission_id)[-1]["event_type"] == "progress"


@pytest.mark.parametrize("progress", [-1, 101, True, 1.5, "50"])
def test_progress_rejects_values_outside_integer_percentage(tmp_path, progress):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prepare dispatch report")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    with pytest.raises(ValueError):
        store.update_progress(mission_id, progress)


def test_progress_cannot_be_changed_outside_running_state(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prepare dispatch report")
    with pytest.raises(InvalidMissionTransition):
        store.update_progress(mission_id, 20)


def test_progress_and_event_history_survive_store_reopen(tmp_path):
    path = tmp_path / "missions.sqlite"
    store = MissionStore(path)
    mission_id = store.create("Prepare dispatch report")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.update_progress(mission_id, 100, detail="All steps finished")
    store.close()

    reopened = MissionStore(path)
    assert reopened.get(mission_id)["progress"] == 100
    assert reopened.list_events(mission_id)[-1]["detail"] == "All steps finished"


def test_event_history_limit_is_validated(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prepare dispatch report")
    with pytest.raises(ValueError):
        store.list_events(mission_id, limit=0)


def test_legacy_mission_database_is_upgraded_without_losing_rows(tmp_path):
    import sqlite3

    path = tmp_path / "legacy.sqlite"
    db = sqlite3.connect(path)
    db.execute("""
        CREATE TABLE missions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            status TEXT NOT NULL,
            plan_json TEXT,
            detail TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    db.execute(
        "INSERT INTO missions(title,status,created_at,updated_at) VALUES(?,?,?,?)",
        ("Existing mission", "QUEUED", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
    )
    db.commit()
    db.close()

    store = MissionStore(path)
    existing = store.get(1)
    assert existing["title"] == "Existing mission"
    assert existing["progress"] == 0
    assert store.list_events(1) == []


def test_completing_mission_sets_progress_to_100(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Check inventory")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    completed = store.transition(mission_id, "COMPLETED")
    assert completed["progress"] == 100


def test_running_mission_can_pause_and_resume_with_audit_events(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prepare dispatch report")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    paused = store.transition(mission_id, "PAUSED", reason="User paused the mission")
    assert paused["status"] == "PAUSED"
    assert paused["progress"] == 0
    resumed = store.transition(mission_id, "RUNNING", reason="User resumed the mission")
    assert resumed["status"] == "RUNNING"
    events = store.list_events(mission_id)
    assert [event["to_status"] for event in events if event["event_type"] == "status_changed"] == [
        "PLANNED", "RUNNING", "PAUSED", "RUNNING"
    ]


def test_paused_mission_cannot_update_progress_until_resumed(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prepare dispatch report")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.transition(mission_id, "PAUSED")
    with pytest.raises(InvalidMissionTransition):
        store.update_progress(mission_id, 30)


def test_step_cannot_be_marked_complete_before_it_starts(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Track step lifecycle")
    store.initialize_step_runs(mission_id, [{
        "id": "one", "title": "One", "specialist": "research",
        "capability": "research.summarize", "input": {},
    }])
    with pytest.raises(ValueError, match="RUNNING"):
        store.record_step_finished(mission_id, "one", result={"ok": True})


def test_step_cannot_be_completed_twice_or_changed_after_completion(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Track step lifecycle")
    store.initialize_step_runs(mission_id, [{
        "id": "one", "title": "One", "specialist": "research",
        "capability": "research.summarize", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "one")
    store.record_step_finished(mission_id, "one", result={"ok": True})
    with pytest.raises(ValueError, match="RUNNING"):
        store.record_step_finished(mission_id, "one", error="late failure")
    assert store.list_step_runs(mission_id)[0]["status"] == "COMPLETED"


def test_interrupted_step_is_persisted_and_can_only_be_explicitly_reset(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Recover interrupted work")
    store.initialize_step_runs(mission_id, [{
        "id": "upload", "title": "Upload report", "specialist": "files",
        "capability": "files.upload", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "upload")
    store.record_step_interrupted(mission_id, "upload")
    store.transition(mission_id, "PAUSED")
    step = store.list_step_runs(mission_id)[0]
    assert step["status"] == "INTERRUPTED"
    assert "outcome" in step["error"].casefold()
    assert any(event["event_type"] == "step_interrupted" for event in store.list_events(mission_id))
    with pytest.raises(ValueError, match="interrupted"):
        store.record_step_interrupted(mission_id, "upload")
    assert store.reset_interrupted_step(mission_id, "upload") is True
    step = store.list_step_runs(mission_id)[0]
    assert step["status"] == "PENDING"
    assert step["error"] is None
    assert step["attempts"] == 1
    assert store.list_events(mission_id)[-1]["event_type"] == "step_retry_authorized"


def test_only_interrupted_steps_can_be_reset(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("No blind retry")
    store.initialize_step_runs(mission_id, [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }])
    with pytest.raises(ValueError, match="interrupted"):
        store.reset_interrupted_step(mission_id, "step")
    with pytest.raises(KeyError):
        store.reset_interrupted_step(mission_id, "missing")


def test_interrupted_step_state_survives_reopening_store(tmp_path):
    path = tmp_path / "missions.sqlite"
    store = MissionStore(path)
    mission_id = store.create("Persist interruption")
    store.initialize_step_runs(mission_id, [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "step")
    store.record_step_interrupted(mission_id, "step")
    store.close()
    reopened = MissionStore(path)
    assert reopened.list_step_runs(mission_id)[0]["status"] == "INTERRUPTED"
    assert reopened.list_events(mission_id)[-1]["event_type"] == "step_interrupted"


def test_mission_store_connection_can_be_used_from_worker_thread(tmp_path):
    from threading import Thread

    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Created on UI thread")
    results = []
    errors = []

    def worker():
        try:
            results.append(store.get(mission_id)["title"])
            store.transition(mission_id, "PLANNED")
            results.append(store.get(mission_id)["status"])
        except Exception as exc:
            errors.append(exc)

    thread = Thread(target=worker)
    thread.start()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert errors == []
    assert results == ["Created on UI thread", "PLANNED"]
    store.close()


def test_mission_store_serializes_concurrent_creates_and_reads(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    store = MissionStore(tmp_path / "missions.sqlite")

    def create_many(worker_id):
        created = [
            store.create(f"Worker {worker_id} mission {index}")
            for index in range(10)
        ]
        return created

    with ThreadPoolExecutor(max_workers=4) as pool:
        batches = list(pool.map(create_many, range(4)))

    ids = [mission_id for batch in batches for mission_id in batch]
    assert len(ids) == 40
    assert len(set(ids)) == 40
    assert len(store.list(limit=100)) == 40
    store.close()


def test_mission_store_ui_reads_can_overlap_worker_updates(tmp_path):
    from threading import Thread

    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("UI and worker coordination")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    failures = []

    def worker():
        try:
            for progress in range(1, 51):
                store.update_progress(mission_id, progress)
        except Exception as exc:
            failures.append(exc)

    thread = Thread(target=worker)
    thread.start()
    while thread.is_alive():
        store.list(limit=10)
        store.list_events(mission_id, limit=100)
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert failures == []
    assert store.get(mission_id)["progress"] == 50
    store.close()

def test_step_result_storage_rejects_oversized_json_without_finishing_step(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Bound mission result storage")
    store.initialize_step_runs(mission_id, [{
        "id": "one", "title": "One", "specialist": "research",
        "capability": "research.summarize", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "one")

    with pytest.raises(ValueError, match="64 KB"):
        store.record_step_finished(mission_id, "one", result={"text": "x" * (64 * 1024)})

    saved = store.list_step_runs(mission_id)[0]
    assert saved["status"] == "RUNNING"
    assert saved["result"] is None
    assert saved["error"] is None


def test_step_result_storage_accepts_result_at_encoded_size_limit(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Accept bounded mission result")
    store.initialize_step_runs(mission_id, [{
        "id": "one", "title": "One", "specialist": "research",
        "capability": "research.summarize", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "one")

    store.record_step_finished(mission_id, "one", result={"ok": True, "text": "x" * (64 * 1024 - 30)})

    saved = store.list_step_runs(mission_id)[0]
    assert saved["status"] == "COMPLETED"
    assert saved["result"]["ok"] is True

def test_mission_step_input_rejects_excessive_nesting(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Reject deeply nested input")
    nested = {}
    cursor = nested
    for _ in range(10):
        cursor["child"] = {}
        cursor = cursor["child"]

    with pytest.raises(ValueError, match="bounded JSON"):
        store.initialize_step_runs(mission_id, [{
            "id": "one", "title": "One", "specialist": "research",
            "capability": "research.lookup", "input": nested,
        }])


def test_mission_step_input_rejects_excessive_value_count(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Reject oversized structure")
    with pytest.raises(ValueError, match="bounded JSON"):
        store.initialize_step_runs(mission_id, [{
            "id": "one", "title": "One", "specialist": "research",
            "capability": "research.lookup", "input": {"values": list(range(4100))},
        }])


def test_mission_step_input_rejects_non_string_object_keys(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Reject invalid object keys")
    with pytest.raises(ValueError, match="bounded JSON"):
        store.initialize_step_runs(mission_id, [{
            "id": "one", "title": "One", "specialist": "research",
            "capability": "research.lookup", "input": {1: "not a JSON object key"},
        }])


def test_mission_step_result_rejects_excessive_nesting_without_state_change(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Reject deeply nested result")
    store.initialize_step_runs(mission_id, [{
        "id": "one", "title": "One", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "one")
    nested = {}
    cursor = nested
    for _ in range(10):
        cursor["child"] = {}
        cursor = cursor["child"]

    with pytest.raises(ValueError, match="bounded JSON"):
        store.record_step_finished(mission_id, "one", result=nested)

    assert store.list_step_runs(mission_id)[0]["status"] == "RUNNING"


def test_mission_step_result_rejects_excessive_value_count_without_state_change(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Reject oversized result structure")
    store.initialize_step_runs(mission_id, [{
        "id": "one", "title": "One", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "one")

    with pytest.raises(ValueError, match="bounded JSON"):
        store.record_step_finished(mission_id, "one", result={"values": list(range(4100))})

    assert store.list_step_runs(mission_id)[0]["status"] == "RUNNING"

def test_mission_step_input_rejects_circular_data(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Reject circular input")
    circular = {}
    circular["self"] = circular

    with pytest.raises(ValueError, match="bounded JSON"):
        store.initialize_step_runs(mission_id, [{
            "id": "one", "title": "One", "specialist": "research",
            "capability": "research.lookup", "input": circular,
        }])


def test_mission_step_input_rejects_oversized_object_and_array_shapes(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Reject oversized containers")
    for payload in [{"values": list(range(257))}, {f"key_{i}": i for i in range(129)}]:
        with pytest.raises(ValueError, match="bounded JSON"):
            store.initialize_step_runs(mission_id, [{
                "id": "one", "title": "One", "specialist": "research",
                "capability": "research.lookup", "input": payload,
            }])


def test_mission_step_result_rejects_circular_data_without_state_change(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Reject circular result")
    store.initialize_step_runs(mission_id, [{
        "id": "one", "title": "One", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "one")
    circular = []
    circular.append(circular)

    with pytest.raises(ValueError, match="bounded JSON"):
        store.record_step_finished(mission_id, "one", result=circular)

    assert store.list_step_runs(mission_id)[0]["status"] == "RUNNING"




def test_mission_plan_rejects_excessive_nesting(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    nested = {}
    cursor = nested
    for _ in range(10):
        cursor["child"] = {}
        cursor = cursor["child"]

    with pytest.raises(ValueError, match="bounded JSON"):
        store.create("Reject deeply nested plan", plan=nested)


def test_mission_plan_rejects_excessive_value_count(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError, match="bounded JSON"):
        store.create("Reject oversized plan", plan={"values": list(range(4100))})


def test_mission_plan_rejects_non_string_object_keys(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError, match="bounded JSON"):
        store.create("Reject invalid plan keys", plan={"nested": {1: "invalid"}})


def test_mission_plan_rejects_circular_data(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    plan = {}
    plan["self"] = plan

    with pytest.raises(ValueError, match="bounded JSON"):
        store.create("Reject circular plan", plan=plan)


def test_mission_plan_rejection_does_not_create_partial_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError, match="bounded JSON"):
        store.create("Reject oversized plan", plan={"values": list(range(4100))})

    assert store.list() == []
    assert store.db.execute("SELECT COUNT(*) FROM mission_events").fetchone()[0] == 0


@pytest.mark.parametrize("number", [float("nan"), float("inf"), float("-inf")])
def test_mission_plan_rejects_non_finite_numbers(tmp_path, number):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError, match="bounded JSON"):
        store.create("Reject non-finite plan number", plan={"value": number})


def test_mission_plan_accepts_strings_over_50000_within_encoded_limit(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create(
        "Accept bounded long plan string", plan={"value": "x" * 50001}
    )
    assert len(store.get(mission_id)["plan"]["value"]) == 50001


def test_mission_plan_rejects_encoded_size_over_256_kb(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError, match="256 KB"):
        store.create("Reject oversized encoded plan", plan={"value": ["x" * 50000 for _ in range(6)]})


def test_mission_plan_rejects_non_json_container_types(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    with pytest.raises(ValueError, match="bounded JSON"):
        store.create("Reject tuple in plan", plan={"values": (1, 2, 3)})


def test_saved_mission_plan_is_detached_from_caller_mutations(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    plan = {"steps": ["inspect"]}
    mission_id = store.create("Snapshot mission plan", plan=plan)

    plan["steps"].append("mutated-after-save")

    assert store.get(mission_id)["plan"] == {"steps": ["inspect"]}


def test_mission_step_cannot_start_before_dependencies_complete(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Enforce mission dependency order")
    store.initialize_step_runs(mission_id, [
        {"id": "prepare", "title": "Prepare", "specialist": "research",
         "capability": "research.prepare", "input": {}},
        {"id": "execute", "title": "Execute", "specialist": "research",
         "capability": "research.execute", "input": {}, "depends_on": ["prepare"]},
    ])

    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    with pytest.raises(ValueError, match="dependencies"):
        store.record_step_started(mission_id, "execute")

    assert store.list_step_runs(mission_id)[1]["status"] == "PENDING"


def test_mission_step_starts_after_all_dependencies_complete(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Allow ordered mission execution")
    store.initialize_step_runs(mission_id, [
        {"id": "prepare", "title": "Prepare", "specialist": "research",
         "capability": "research.prepare", "input": {}},
        {"id": "execute", "title": "Execute", "specialist": "research",
         "capability": "research.execute", "input": {}, "depends_on": ["prepare"]},
    ])

    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "prepare")
    store.record_step_finished(mission_id, "prepare", result={"ready": True})
    store.record_step_started(mission_id, "execute")

    assert [step["status"] for step in store.list_step_runs(mission_id)] == [
        "COMPLETED", "RUNNING"
    ]


def test_mission_step_is_blocked_when_dependency_failed(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Block dependent step after failure")
    store.initialize_step_runs(mission_id, [
        {"id": "prepare", "title": "Prepare", "specialist": "research",
         "capability": "research.prepare", "input": {}},
        {"id": "execute", "title": "Execute", "specialist": "research",
         "capability": "research.execute", "input": {}, "depends_on": ["prepare"]},
    ])

    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "prepare")
    store.record_step_finished(mission_id, "prepare", error="Preparation failed")

    with pytest.raises(ValueError, match="dependencies"):
        store.record_step_started(mission_id, "execute")

    assert store.list_step_runs(mission_id)[1]["status"] == "PENDING"


def test_mission_cannot_complete_while_any_step_is_pending_or_running(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prevent premature mission completion")
    store.initialize_step_runs(mission_id, [
        {"id": "first", "title": "First", "specialist": "research",
         "capability": "research.first", "input": {}},
        {"id": "second", "title": "Second", "specialist": "research",
         "capability": "research.second", "input": {}},
    ])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "first")
    store.record_step_finished(mission_id, "first", result={"ok": True})

    with pytest.raises(InvalidMissionTransition, match="steps"):
        store.transition(mission_id, "COMPLETED")

    assert store.get(mission_id)["status"] == "RUNNING"


def test_mission_completes_when_every_persisted_step_is_completed(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Complete mission after all steps")
    store.initialize_step_runs(mission_id, [
        {"id": "first", "title": "First", "specialist": "research",
         "capability": "research.first", "input": {}},
        {"id": "second", "title": "Second", "specialist": "research",
         "capability": "research.second", "input": {}},
    ])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    for step_id in ("first", "second"):
        store.record_step_started(mission_id, step_id)
        store.record_step_finished(mission_id, step_id, result={"ok": True})

    completed = store.transition(mission_id, "COMPLETED")
    assert completed["status"] == "COMPLETED"
    assert completed["progress"] == 100


def test_mission_without_persisted_steps_can_complete_normally(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Legacy mission without step records")
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")

    assert store.transition(mission_id, "COMPLETED")["status"] == "COMPLETED"


def test_paused_mission_cannot_resume_while_interrupted_steps_remain(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Require review before mission resume")
    store.initialize_step_runs(mission_id, [
        {"id": "first", "title": "First", "specialist": "research",
         "capability": "research.first", "input": {}},
        {"id": "second", "title": "Second", "specialist": "research",
         "capability": "research.second", "input": {}},
    ])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "first")
    store.record_step_started(mission_id, "second")
    store.recover_running_mission(mission_id)

    with pytest.raises(InvalidMissionTransition, match="interrupted"):
        store.transition(mission_id, "RUNNING")

    assert store.get(mission_id)["status"] == "PAUSED"
    assert [step["status"] for step in store.list_step_runs(mission_id)] == [
        "INTERRUPTED", "INTERRUPTED"
    ]

    store.reset_interrupted_step(mission_id, "first")
    with pytest.raises(InvalidMissionTransition, match="interrupted"):
        store.transition(mission_id, "RUNNING")

    store.reset_interrupted_step(mission_id, "second")
    resumed = store.transition(mission_id, "RUNNING")
    assert resumed["status"] == "RUNNING"
    assert [step["status"] for step in store.list_step_runs(mission_id)] == [
        "PENDING", "PENDING"
    ]


def test_paused_mission_cannot_resume_with_a_step_still_running(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Prevent duplicate in-flight execution")
    store.initialize_step_runs(mission_id, [{
        "id": "step", "title": "Step", "specialist": "research",
        "capability": "research.lookup", "input": {},
    }])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "step")
    store.transition(mission_id, "PAUSED")

    with pytest.raises(InvalidMissionTransition, match="in-flight"):
        store.transition(mission_id, "RUNNING")

    assert store.get(mission_id)["status"] == "PAUSED"
    assert store.list_step_runs(mission_id)[0]["status"] == "RUNNING"


def test_recovery_preserves_completed_steps_and_quarantines_only_running_steps(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Preserve completed mission work")
    store.initialize_step_runs(mission_id, [
        {"id": "done", "title": "Done", "specialist": "research",
         "capability": "research.done", "input": {}},
        {"id": "active", "title": "Active", "specialist": "research",
         "capability": "research.active", "input": {}},
    ])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "done")
    store.record_step_finished(mission_id, "done", result={"saved": True})
    store.record_step_started(mission_id, "active")

    recovered = store.recover_running_mission(mission_id)
    steps = store.list_step_runs(mission_id)

    assert recovered["interrupted_steps"] == ["active"]
    assert steps[0]["status"] == "COMPLETED"
    assert steps[0]["result"] == {"saved": True}
    assert steps[1]["status"] == "INTERRUPTED"
