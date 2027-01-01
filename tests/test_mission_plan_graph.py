import pytest

from manisha.core.missions import MissionStore
from manisha.core.orchestration import (
    MissionPlanError, MissionRunner, SpecialistRegistry, validate_mission_plan,
)


def step(step_id, dependencies=()):
    return {
        "id": step_id, "title": step_id, "specialist": "worker",
        "capability": "worker.execute", "input": {"id": step_id},
        "depends_on": list(dependencies),
    }


def test_forward_reference_is_sorted_before_dependent():
    plan = {"steps": [step("finish", ["prepare"]), step("prepare")]}
    assert [item["id"] for item in validate_mission_plan(plan)] == ["prepare", "finish"]


def test_stable_sort_preserves_independent_step_order():
    plan = {"steps": [step("z"), step("b"), step("m")]}
    assert [item["id"] for item in validate_mission_plan(plan)] == ["z", "b", "m"]


def test_diamond_graph_is_topologically_sorted():
    plan = {"steps": [
        step("finish", ["left", "right"]), step("right", ["start"]),
        step("start"), step("left", ["start"]),
    ]}
    assert [item["id"] for item in validate_mission_plan(plan)] == [
        "start", "right", "left", "finish"
    ]


def test_multiple_roots_keep_original_relative_order():
    plan = {"steps": [step("child", ["root_b", "root_a"]), step("root_b"), step("root_a")]}
    assert [item["id"] for item in validate_mission_plan(plan)] == [
        "root_b", "root_a", "child"
    ]


def test_runner_executes_forward_dependencies_in_dependency_order(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite")
    mission_id = store.create("Graph", plan={"steps": [step("second", ["first"]), step("first")]})
    calls = []
    registry = SpecialistRegistry()
    registry.register("worker", {"worker.execute"},
                      lambda capability, payload: calls.append(payload["id"]) or {"ok": True})
    result = MissionRunner(store, registry).run(mission_id)
    assert result["status"] == "COMPLETED"
    assert calls == ["first", "second"]
    assert [item["step_id"] for item in store.list_step_runs(mission_id)] == ["first", "second"]


@pytest.mark.parametrize("dependencies", [
    ["missing"], ["other", "missing"], [""], [1], [None], ["x", "x"],
])
def test_invalid_dependency_references_are_rejected(dependencies):
    with pytest.raises(MissionPlanError):
        validate_mission_plan({"steps": [step("x", dependencies), step("other")]})


def test_self_dependency_is_rejected():
    with pytest.raises(MissionPlanError, match="itself"):
        validate_mission_plan({"steps": [step("x", ["x"])]})


@pytest.mark.parametrize("steps", [
    [step("a", ["b"]), step("b", ["a"])],
    [step("a", ["b"]), step("b", ["c"]), step("c", ["a"])],
    [step("a", ["b"]), step("b", ["c"]), step("c", ["d"]), step("d", ["a"])],
])
def test_dependency_cycles_are_rejected(steps):
    with pytest.raises(MissionPlanError, match="cycle"):
        validate_mission_plan({"steps": steps})


def test_duplicate_step_ids_are_rejected():
    with pytest.raises(MissionPlanError, match="Duplicate step id"):
        validate_mission_plan({"steps": [step("same"), step("same")]})


def test_validation_does_not_mutate_original_plan():
    plan = {"steps": [step("child", ["parent"]), step("parent")]}
    before = repr(plan)
    validate_mission_plan(plan)
    assert repr(plan) == before


def test_reverse_ordered_100_step_chain_is_supported():
    steps = [step(f"s{i}", [f"s{i-1}"] if i else []) for i in reversed(range(100))]
    assert [item["id"] for item in validate_mission_plan({"steps": steps})] == [
        f"s{i}" for i in range(100)
    ]


def test_100_independent_steps_keep_input_order():
    steps = [step(f"node_{i}") for i in range(100)]
    assert [item["id"] for item in validate_mission_plan({"steps": steps})] == [
        f"node_{i}" for i in range(100)
    ]


def test_maximum_99_dependencies_are_supported_within_100_step_limit():
    steps = [step(f"root{i}") for i in range(99)]
    steps.append(step("child", [f"root{i}" for i in range(99)]))
    ordered = validate_mission_plan({"steps": steps})
    assert len(ordered) == 100
    assert ordered[-1]["id"] == "child"


def test_non_finite_payload_is_still_rejected_after_graph_validation():
    invalid = step("root")
    invalid["input"] = {"bad": float("nan")}
    with pytest.raises(MissionPlanError):
        validate_mission_plan({"steps": [step("child", ["root"]), invalid]})


def test_unknown_step_fields_remain_rejected():
    invalid = step("root")
    invalid["shell"] = "not allowed"
    with pytest.raises(MissionPlanError):
        validate_mission_plan({"steps": [invalid]})
