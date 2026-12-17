import json

import pytest

import mcm
import protocol

DEV = protocol.ROOT / "evals/dev"


@pytest.fixture(autouse=True)
def fresh_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(protocol, "RUNS", tmp_path / "runs")


def prepare(case):
    instance = DEV / f"{case}.json"
    assert mcm.main(["model", "--instance", str(instance), "--run-id", "trial", "--dev-fixture"]) == 0
    model = protocol.RUNS / "trial/model.json"
    assert mcm.main(["solve", "--model", str(model), "--run-id", "trial"]) == 0
    return model, protocol.RUNS / "trial/solve_result.json", instance


def audit(sources, expected_status=0):
    model, result, instance = sources
    assert mcm.main(["review", "--model", str(model), "--result", str(result), "--instance", str(instance),
                     "--run-id", "trial"]) == expected_status
    data, _ = protocol.read_json(protocol.RUNS / "trial/review.json", "review")
    assert data["verdict"] == "fail" if expected_status else data["verdict"] in {"pass", "partial"}
    return data


@pytest.mark.parametrize("case,cost,ties", [
    ("b-facility-basic", 18, 1), ("b-facility-tie", 9, 2),
    ("b-facility-indivisible", None, 0), ("b-facility-shortage", None, 0),
])
def test_independent_facility(case, cost, ties):
    data = audit(prepare(case))
    assert data["verdict"] == "pass"
    assert data["objective_recomputed"] == cost
    check = data["checks"]["optimality_or_infeasibility"]
    assert check["best"] == cost and check["optimum_count"] == ties


@pytest.mark.parametrize("case,cost", [
    ("d-flow-basic", 21), ("d-flow-circulation", -2), ("d-flow-parallel", 8),
])
def test_independent_flow_certificate(case, cost):
    data = audit(prepare(case))
    assert data["verdict"] == "pass"
    assert data["objective_recomputed"] == cost
    assert data["checks"]["optimality_or_infeasibility"]["negative_cycle"] is False
    assert data["checks"]["raw_instance_fingerprint"] == "matched"


@pytest.mark.parametrize("case,cut", [("d-flow-disconnected", 0), ("d-flow-shortage", 3)])
def test_flow_infeasible_by_cut(case, cut):
    data = audit(prepare(case))
    check = data["checks"]["optimality_or_infeasibility"]
    assert data["verdict"] == "pass"
    assert check["capacity"] == cut < check["required_supply"]


def test_lp_verified_dual_or_partial():
    data = audit(prepare("lp-bounded"))
    assert data["verdict"] == "pass"
    assert data["checks"]["optimality_or_infeasibility"]["dual_primal_match"]
    assert data["objective_recomputed"] == -10


def test_lp_unbounded_stays_partial():
    data = audit(prepare("lp-unbounded"))
    assert data["verdict"] == "partial"
    assert data["issues"][0]["location"] == "outcome"


def corrupt(case, edit):
    sources = prepare(case)
    result, _ = protocol.read_json(sources[1])
    edit(result)
    changed = sources[1].with_name("changed.json")
    changed.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return audit((sources[0], changed, sources[2]), expected_status=2)


def test_catches_wrong_objective():
    data = corrupt("b-facility-basic", lambda r: r.update(objective=0))
    issue = next(item for item in data["issues"] if item["location"] == "objective")
    assert issue["severity"] == "critical"
    assert "18" in issue["evidence"] and issue["recommendation"]


def test_catches_feasible_but_suboptimal_flow():
    def add_expensive_flow(result):
        # Supply and demand still balance, yet the zero-use cheap parallel arc can improve the cost.
        result["solution"]["flows"].update({"s-i-cheap": 0, "s-i-expensive": 2})
        result.update(objective=12, best_bound=12)

    data = corrupt("d-flow-parallel", add_expensive_flow)
    assert data["checks"]["optimality_or_infeasibility"]["negative_cycle"] is True
    assert any(item["location"] == "outcome" for item in data["issues"])


def test_catches_flow_capacity_and_conservation():
    data = corrupt("d-flow-basic", lambda r: r["solution"]["flows"].update({"a-x": 9}))
    locations = {item["location"] for item in data["issues"]}
    assert {"solution.flows.a-x", "node.a.balance"} <= locations


def test_catches_nonmatching_hash():
    data = corrupt("lp-bounded", lambda r: r["inputs"][0].update(sha256="0" * 64))
    assert data["issues"][0]["location"] == "solve_result.inputs[0]"


def test_catches_bad_lp_dual():
    data = corrupt("lp-bounded", lambda r: r["certificate"]["upper"].update(x="invalid"))
    assert any(item["location"] == "certificate" for item in data["issues"])
