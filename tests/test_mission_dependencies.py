import pytest

from manisha.core.missions import MissionStore
from manisha.core.orchestration import (
    MissionPlanError, MissionRunner, SpecialistRegistry, validate_mission_plan,
)


def step(step_id, *, depends_on=None, capability=None):
    result = {
        "id": step_id,
        "title": step_id.title(),
        "specialist": "research",
        "capability": capability or f"research.{step_id}",
        "input": {},
    }
    if depends_on is not None:
        result["depends_on"] = depends_on
    return result


def test_plan_normalizes_explicit_dependencies():
    normalized = validate_mission_plan({
        "steps": [step("collect"), step("analyze", depends_on=["collect"])],
    })
    assert normalized[0]["depends_on"] == []
    assert normalized[1]["depends_on"] == ["collect"]


@pytest.mark.parametrize("dependencies", [
    ["missing"], ["later"], ["analyze"], "collect", [1],
])
def test_plan_rejects_unknown_forward_duplicate_self_or_malformed_dependencies(dependencies):
    with pytest.raises(MissionPlanError):
        validate_mission_plan({
            "steps": [step("first", depends_on=dependencies), step("later")],
        })


def test_runner_does_not_start_dependent_step_when_dependency_failed(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    plan = {"steps": [step("collect"), step("analyze", depends_on=["collect"])]}
    mission_id = store.create("Dependency failure", plan=plan)
    calls = []

    def handler(capability, payload):
        calls.append(capability)
        if capability == "research.collect":
            raise RuntimeError("upstream failed")
        return {"ok": True}

    registry = SpecialistRegistry()
    registry.register("research", {"research.collect", "research.analyze"}, handler)
    result = MissionRunner(store, registry).run(mission_id)

    assert result["status"] == "BLOCKED"
    assert calls == ["research.collect"]
    assert [item["status"] for item in store.list_step_runs(mission_id)] == ["FAILED", "PENDING"]


def test_runner_resumes_dependency_chain_without_repeating_completed_prerequisite(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    plan = {"steps": [step("collect"), step("analyze", depends_on=["collect"])]}
    mission_id = store.create("Dependency resume", plan=plan)
    calls = []
    fail_once = {"value": True}

    def handler(capability, payload):
        calls.append(capability)
        if capability == "research.analyze" and fail_once["value"]:
            fail_once["value"] = False
            raise RuntimeError("temporary failure")
        return {"ok": True}

    registry = SpecialistRegistry()
    registry.register("research", {"research.collect", "research.analyze"}, handler)
    runner = MissionRunner(store, registry)

    assert runner.run(mission_id)["status"] == "BLOCKED"
    assert runner.run(mission_id)["status"] == "COMPLETED"
    assert calls == ["research.collect", "research.analyze", "research.analyze"]


def test_stored_step_definition_detects_dependency_plan_tampering(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Immutable dependencies", plan={"steps": [
        step("collect"), step("analyze", depends_on=["collect"]),
    ]})
    steps = validate_mission_plan(store.get(mission_id)["plan"])
    store.initialize_step_runs(mission_id, steps)
    tampered = [dict(item) for item in steps]
    tampered[1]["depends_on"] = []
    with pytest.raises(ValueError, match="differ"):
        store.initialize_step_runs(mission_id, tampered)



def test_plan_rejects_duplicate_dependencies():
    with pytest.raises(MissionPlanError, match="duplicates"):
        validate_mission_plan({
            "steps": [step("collect"), step("analyze", depends_on=["collect", "collect"])],
        })


def test_existing_mission_step_database_is_migrated_for_dependencies(tmp_path):
    import sqlite3

    path = tmp_path / "legacy-missions.sqlite"
    store = MissionStore(path)
    mission_id = store.create("Legacy dependency schema")
    store.initialize_step_runs(mission_id, validate_mission_plan({
        "steps": [step("collect")],
    }))
    store.close()

    with sqlite3.connect(path) as connection:
        connection.execute("ALTER TABLE mission_step_runs DROP COLUMN depends_on_json")

    migrated = MissionStore(path)
    assert migrated.list_step_runs(mission_id)[0]["depends_on"] == []
