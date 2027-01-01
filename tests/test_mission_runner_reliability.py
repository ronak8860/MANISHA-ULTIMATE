import math
from threading import Barrier, Event, Thread

import pytest

from manisha.core.missions import MissionStore
from manisha.core.orchestration import (
    MissionRunner, SpecialistError, SpecialistRegistry, _bounded_result,
)


def one_step_plan():
    return {"steps": [{
        "id": "lookup", "title": "Look up dispatch",
        "specialist": "research", "capability": "research.lookup",
        "input": {"topic": "dispatch"},
    }]}


def make_registry(handler):
    registry = SpecialistRegistry()
    registry.register("research", {"research.lookup"}, handler)
    return registry



def test_atomic_mission_claim_allows_only_one_runner_across_store_instances(tmp_path):
    database = tmp_path / "shared-missions.sqlite"
    first_store = MissionStore(database)
    mission_id = first_store.create("Atomic claim", plan=one_step_plan())
    first_store.initialize_step_runs(mission_id, one_step_plan()["steps"])
    second_store = MissionStore(database)
    barrier = Barrier(2)
    outcomes = []

    def claim(store):
        barrier.wait(timeout=5)
        outcomes.append(store.claim_for_run(mission_id))

    workers = [
        Thread(target=claim, args=(first_store,)),
        Thread(target=claim, args=(second_store,)),
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(5)
    assert all(not worker.is_alive() for worker in workers)
    assert sorted(outcomes) == [False, True]
    assert first_store.get(mission_id)["status"] == "RUNNING"
    assert first_store.list_step_runs(mission_id)[0]["status"] == "PENDING"


def test_runner_refuses_to_join_an_already_running_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Already running", plan=one_step_plan())
    store.initialize_step_runs(mission_id, one_step_plan()["steps"])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    calls = []
    result = MissionRunner(store, make_registry(lambda cap, payload: calls.append(payload))).run(mission_id)
    assert result["status"] == "ALREADY_RUNNING"
    assert calls == []
    assert store.list_step_runs(mission_id)[0]["status"] == "PENDING"


def test_runner_concurrent_second_invocation_cannot_dispatch_same_step(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Concurrent run", plan=one_step_plan())
    entered, release = Event(), Event()
    calls = []

    def handler(capability, payload):
        calls.append(payload["topic"])
        entered.set()
        assert release.wait(5)
        return {"ok": True}

    runner = MissionRunner(store, make_registry(handler))
    first_result = []
    worker = Thread(target=lambda: first_result.append(runner.run(mission_id)))
    worker.start()
    assert entered.wait(5)
    second = runner.run(mission_id)
    assert second["status"] == "ALREADY_RUNNING"
    release.set()
    worker.join(5)
    assert not worker.is_alive()
    assert first_result[0]["status"] == "COMPLETED"
    assert calls == ["dispatch"]
    assert store.list_step_runs(mission_id)[0]["attempts"] == 1



def test_two_runner_instances_cannot_dispatch_one_mission_concurrently(tmp_path):
    database = tmp_path / "two-runners.sqlite"
    first_store = MissionStore(database)
    mission_id = first_store.create("Cross-instance run", plan=one_step_plan())
    second_store = MissionStore(database)
    claim_barrier = Barrier(2)
    entered, release = Event(), Event()
    calls = []

    for store in (first_store, second_store):
        original_claim = store.claim_for_run

        def synchronized_claim(mission_id, *args, original=original_claim, **kwargs):
            claim_barrier.wait(timeout=5)
            return original(mission_id, *args, **kwargs)

        store.claim_for_run = synchronized_claim

    def handler(capability, payload):
        calls.append(payload["topic"])
        entered.set()
        assert release.wait(5)
        return {"ok": True}

    registry = make_registry(handler)
    runners = [MissionRunner(first_store, registry), MissionRunner(second_store, registry)]
    results = []
    workers = [
        Thread(target=lambda runner=runner: results.append(runner.run(mission_id)))
        for runner in runners
    ]
    for worker in workers:
        worker.start()
    assert entered.wait(5)
    release.set()
    for worker in workers:
        worker.join(5)
    assert all(not worker.is_alive() for worker in workers)
    assert calls == ["dispatch"]
    assert sum(result["status"] == "COMPLETED" for result in results) == 1
    assert sum(result["status"] == "ALREADY_RUNNING" for result in results) == 1
    assert first_store.get(mission_id)["status"] == "COMPLETED"
    assert first_store.list_step_runs(mission_id)[0]["attempts"] == 1


def test_none_specialist_result_is_persisted_as_explicit_null_value(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Null result", plan=one_step_plan())
    result = MissionRunner(store, make_registry(lambda cap, payload: None)).run(mission_id)
    assert result["status"] == "COMPLETED"
    assert store.list_step_runs(mission_id)[0]["result"] == {"value": None}


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_non_finite_specialist_numbers_are_safely_sanitized(value):
    assert _bounded_result({"score": value}) == {"score": "[non-finite number omitted]"}


def test_text_secret_redaction_covers_authorization_cookie_and_private_key():
    result = _bounded_result({
        "message": "authorization=abc123 cookie: session987 private_key=key456"
    })
    text = result["message"]
    assert "abc123" not in text
    assert "session987" not in text
    assert "key456" not in text
    assert text.count("[REDACTED]") == 3


def test_specialist_registry_dispatch_rejects_non_string_identifiers():
    registry = make_registry(lambda cap, payload: {"ok": True})
    with pytest.raises(SpecialistError):
        registry.dispatch([], "research.lookup", {})
    with pytest.raises(SpecialistError):
        registry.dispatch("research", [], {})


def test_specialist_registry_registration_rejects_unhashable_capabilities():
    registry = SpecialistRegistry()
    with pytest.raises(ValueError, match="capabilities"):
        registry.register("research", [["research.lookup"]], lambda cap, payload: {})


def test_specialist_descriptions_are_deterministic():
    registry = SpecialistRegistry()
    registry.register("zebra", {"zebra.run"}, lambda cap, payload: {})
    registry.register("alpha", {"alpha.run"}, lambda cap, payload: {})
    assert [item["name"] for item in registry.describe()] == ["alpha", "zebra"]


def test_specialist_dispatch_does_not_allow_handler_to_mutate_callers_nested_payload():
    registry = make_registry(lambda cap, payload: payload["nested"].update({"changed": True}) or payload)
    source = {"nested": {"original": True}}
    registry.dispatch("research", "research.lookup", source)
    assert source == {"nested": {"original": True}}


def test_failed_specialist_error_does_not_leak_provider_exception_text(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Provider error", plan=one_step_plan())
    def fail(capability, payload):
        raise RuntimeError("Authorization: secret-provider-token")
    result = MissionRunner(store, make_registry(fail)).run(mission_id)
    assert result["status"] == "BLOCKED"
    assert "secret-provider-token" not in str(result)
    assert store.list_step_runs(mission_id)[0]["error"] == "Step execution failed; details were withheld."


def test_completed_mission_remains_idempotent_after_runner_recreation(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Completed once", plan=one_step_plan())
    calls = []
    assert MissionRunner(store, make_registry(lambda cap, payload: calls.append(1) or {"ok": True})).run(mission_id)["status"] == "COMPLETED"
    assert MissionRunner(store, make_registry(lambda cap, payload: calls.append(2) or {"ok": True})).run(mission_id)["status"] == "COMPLETED"
    assert calls == [1]


def test_running_step_is_never_silently_retried_after_restart(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Crash recovery", plan=one_step_plan())
    store.initialize_step_runs(mission_id, one_step_plan()["steps"])
    store.transition(mission_id, "PLANNED")
    store.transition(mission_id, "RUNNING")
    store.record_step_started(mission_id, "lookup")
    calls = []
    result = MissionRunner(store, make_registry(lambda cap, payload: calls.append(1))).run(mission_id)
    assert result["status"] == "ALREADY_RUNNING"
    assert calls == []
    assert store.list_step_runs(mission_id)[0]["status"] == "RUNNING"



def test_runner_rejects_non_callable_stop_guard_before_changing_mission_state(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Invalid stop guard", plan=one_step_plan())
    runner = MissionRunner(store, make_registry(lambda cap, payload: {"ok": True}))

    with pytest.raises(ValueError, match="stop guard"):
        runner.run(mission_id, should_stop="not callable")

    assert store.get(mission_id)["status"] == "QUEUED"
    assert store.list_step_runs(mission_id) == []


def test_stop_guard_error_fails_closed_before_dispatch_and_pauses_mission(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Stop guard failure", plan=one_step_plan())
    calls = []

    def broken_guard():
        raise RuntimeError("private diagnostic detail")

    result = MissionRunner(
        store, make_registry(lambda cap, payload: calls.append(payload))
    ).run(mission_id, should_stop=broken_guard)

    assert result["status"] == "PAUSED"
    assert "could not be verified" in result["mission"]["detail"]
    assert "private diagnostic detail" not in str(result)
    assert calls == []
    assert store.list_step_runs(mission_id)[0]["status"] == "PENDING"


def test_stop_guard_error_after_completed_step_preserves_result_and_pauses(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Stop guard changes during run", plan=one_step_plan())
    checks = 0

    def guard():
        nonlocal checks
        checks += 1
        if checks == 1:
            return False
        raise RuntimeError("private diagnostic detail")

    result = MissionRunner(
        store, make_registry(lambda cap, payload: {"completed": True})
    ).run(mission_id, should_stop=guard)

    step = store.list_step_runs(mission_id)[0]
    assert result["status"] == "PAUSED"
    assert step["status"] == "COMPLETED"
    assert step["result"] == {"completed": True}
    assert store.get(mission_id)["status"] == "PAUSED"
    assert "private diagnostic detail" not in str(result)



def test_unexpected_persistence_error_quarantines_inflight_step_before_reraising(tmp_path, monkeypatch):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Uncertain persistence", plan=one_step_plan())
    calls = []

    def handler(capability, payload):
        calls.append(payload["topic"])
        return {"external_action": "may-have-completed"}

    original = store.record_step_finished

    def fail_before_persist(*args, **kwargs):
        raise RuntimeError("private database diagnostic")

    monkeypatch.setattr(store, "record_step_finished", fail_before_persist)
    runner = MissionRunner(store, make_registry(handler))

    with pytest.raises(RuntimeError, match="private database diagnostic"):
        runner.run(mission_id)

    assert store.get(mission_id)["status"] == "PAUSED"
    step = store.list_step_runs(mission_id)[0]
    assert step["status"] == "INTERRUPTED"
    assert step["result"] is None
    assert "uncertain" in step["error"].lower()

    monkeypatch.setattr(store, "record_step_finished", original)
    resumed = runner.run(mission_id)
    assert resumed["status"] == "PAUSED"
    assert calls == ["dispatch"]


def test_unexpected_error_after_step_commit_preserves_completed_result(tmp_path, monkeypatch):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Progress persistence failure", plan=one_step_plan())
    calls = []

    def handler(capability, payload):
        calls.append(payload["topic"])
        return {"saved": True}

    def fail_progress(*args, **kwargs):
        raise RuntimeError("private progress diagnostic")

    monkeypatch.setattr(store, "update_progress", fail_progress)
    runner = MissionRunner(store, make_registry(handler))

    with pytest.raises(RuntimeError, match="private progress diagnostic"):
        runner.run(mission_id)

    assert store.get(mission_id)["status"] == "PAUSED"
    step = store.list_step_runs(mission_id)[0]
    assert step["status"] == "COMPLETED"
    assert step["result"] == {"saved": True}

    monkeypatch.undo()
    result = runner.run(mission_id)
    assert result["status"] == "COMPLETED"
    assert calls == ["dispatch"]



def test_runner_preserves_original_error_if_quarantine_storage_is_unavailable(tmp_path, monkeypatch):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Recovery storage unavailable", plan=one_step_plan())

    def fail_finish(*args, **kwargs):
        raise RuntimeError("original persistence failure")

    def fail_recovery(*args, **kwargs):
        raise RuntimeError("secondary recovery failure")

    monkeypatch.setattr(store, "record_step_finished", fail_finish)
    monkeypatch.setattr(store, "recover_running_mission", fail_recovery)
    runner = MissionRunner(store, make_registry(lambda cap, payload: {"ok": True}))

    with pytest.raises(RuntimeError, match="original persistence failure"):
        runner.run(mission_id)

    assert store.get(mission_id)["status"] == "RUNNING"
    assert store.list_step_runs(mission_id)[0]["status"] == "RUNNING"

    monkeypatch.setattr(store, "recover_running_mission", MissionStore.recover_running_mission.__get__(store))
    recovered = runner.recover_interrupted_mission(mission_id)
    assert recovered["status"] == "PAUSED"
    assert recovered["interrupted_steps"] == ["lookup"]


def test_runner_pauses_at_per_invocation_step_budget_and_resumes_without_replay(tmp_path):
    store = MissionStore(tmp_path / "step-budget.sqlite")
    plan = {"steps": [
        {"id": f"step-{index}", "title": f"Step {index}", "specialist": "research",
         "capability": "research.lookup", "input": {"index": index}}
        for index in range(3)
    ]}
    mission_id = store.create("Bound one invocation", plan=plan)
    calls = []
    runner = MissionRunner(
        store, make_registry(lambda cap, payload: calls.append(payload["index"]) or {"ok": True})
    )

    first = runner.run(mission_id, max_steps=2)
    assert first["status"] == "PAUSED"
    assert first["budget_exhausted"] == "max_steps"
    assert [item["status"] for item in store.list_step_runs(mission_id)] == [
        "COMPLETED", "COMPLETED", "PENDING"
    ]
    assert calls == [0, 1]

    second = runner.run(mission_id, max_steps=2)
    assert second["status"] == "COMPLETED"
    assert calls == [0, 1, 2]


@pytest.mark.parametrize("limit", [0, 101, True, 1.5, "2", None])
def test_runner_rejects_invalid_step_budget_before_claim(tmp_path, limit):
    store = MissionStore(tmp_path / "invalid-step-budget.sqlite")
    mission_id = store.create("Invalid budget", plan=one_step_plan())
    runner = MissionRunner(store, make_registry(lambda cap, payload: {"ok": True}))

    with pytest.raises(ValueError, match="max_steps"):
        runner.run(mission_id, max_steps=limit)

    assert store.get(mission_id)["status"] == "QUEUED"
    assert store.list_step_runs(mission_id) == []


def test_step_budget_does_not_consume_attempt_for_the_next_pending_step(tmp_path):
    store = MissionStore(tmp_path / "budget-attempts.sqlite")
    plan = {"steps": [
        {"id": "one", "title": "One", "specialist": "research",
         "capability": "research.lookup", "input": {}},
        {"id": "two", "title": "Two", "specialist": "research",
         "capability": "research.lookup", "input": {}},
    ]}
    mission_id = store.create("Preserve pending attempt", plan=plan)
    runner = MissionRunner(store, make_registry(lambda cap, payload: {"ok": True}))

    result = runner.run(mission_id, max_steps=1)
    steps = {item["step_id"]: item for item in store.list_step_runs(mission_id)}

    assert result["status"] == "PAUSED"
    assert steps["one"]["attempts"] == 1
    assert steps["two"]["attempts"] == 0
    assert steps["two"]["status"] == "PENDING"


def test_single_step_mission_completes_at_exact_step_budget(tmp_path):
    store = MissionStore(tmp_path / "exact-budget.sqlite")
    mission_id = store.create("Exact budget", plan=one_step_plan())
    calls = []
    runner = MissionRunner(store, make_registry(lambda cap, payload: calls.append(1) or {"ok": True}))

    result = runner.run(mission_id, max_steps=1)

    assert result["status"] == "COMPLETED"
    assert calls == [1]


def test_runner_pauses_on_elapsed_time_budget_between_steps_and_resumes(tmp_path, monkeypatch):
    import manisha.core.orchestration as orchestration

    store = MissionStore(tmp_path / "time-budget.sqlite")
    plan = {"steps": [
        {"id": name, "title": name, "specialist": "research",
         "capability": "research.lookup", "input": {"name": name}}
        for name in ("first", "second")
    ]}
    mission_id = store.create("Time bounded mission", plan=plan)
    clock = iter([10.0, 10.0, 10.0, 12.0, 12.0, 12.0, 12.0])
    monkeypatch.setattr(orchestration.time, "monotonic", lambda: next(clock))
    calls = []
    runner = MissionRunner(store, make_registry(
        lambda cap, payload: calls.append(payload["name"]) or {"ok": True}
    ))

    result = runner.run(mission_id, max_duration_seconds=1)

    assert result["status"] == "PAUSED"
    assert result["budget_exhausted"] == "max_duration_seconds"
    assert calls == ["first"]
    assert [item["status"] for item in store.list_step_runs(mission_id)] == [
        "COMPLETED", "PENDING"
    ]


@pytest.mark.parametrize("limit", [0, -1, 301, True, 1.5, "2", None, float("nan"), float("inf")])
def test_runner_rejects_invalid_duration_budget_before_claim(tmp_path, limit):
    store = MissionStore(tmp_path / "invalid-duration-budget.sqlite")
    mission_id = store.create("Invalid duration budget", plan=one_step_plan())
    runner = MissionRunner(store, make_registry(lambda cap, payload: {"ok": True}))

    with pytest.raises(ValueError, match="max_duration_seconds"):
        runner.run(mission_id, max_duration_seconds=limit)

    assert store.get(mission_id)["status"] == "QUEUED"
    assert store.list_step_runs(mission_id) == []


def test_runner_completes_when_duration_budget_is_not_exhausted(tmp_path):
    store = MissionStore(tmp_path / "duration-completes.sqlite")
    mission_id = store.create("Within duration budget", plan=one_step_plan())
    result = MissionRunner(
        store, make_registry(lambda cap, payload: {"ok": True})
    ).run(mission_id, max_duration_seconds=30)
    assert result["status"] == "COMPLETED"
