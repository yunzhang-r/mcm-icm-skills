"""Exercise experiment provenance, failure behavior and simple analytic comparisons."""
import csv
import json
from pathlib import Path

import pytest

import experiment as exp
import mcm
import protocol

DEV = protocol.ROOT / "evals/dev/phase3-experiment"
PREFIX = "evals/dev/phase3-experiment/"


def plan(name):
    return json.loads((DEV / f"{name}-plan.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def separate_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(protocol, "RUNS", tmp_path / "runs")


def invoke(tmp_path, record, run_id="check", command="experiment", scripts=False):
    path = tmp_path / f"{run_id}.json"
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    options = [command, "--plan", str(path), "--run-id", run_id]
    if scripts:
        options.append("--allow-scripts")
    return mcm.main(options)


def artifact(run_id, file="experiment_manifest.json"):
    return json.loads((protocol.RUNS / run_id / file).read_text(encoding="utf-8"))


def rows(run_id):
    with (protocol.RUNS / run_id / "metrics.csv").open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_controlled_perturbations_and_rng():
    study = plan("b")
    instance, _ = protocol.read_json(protocol.ROOT / study["instance"])
    demand = next(s for s in study["scenarios"] if s["id"] == "demand-up")
    value, changes, failure = exp.modify(instance, demand, 10)
    assert not failure
    assert changes == [{"path": "/data/customers/0/demand", "before": 2, "after": 4}]
    assert value["data"]["customers"][0]["demand"] == 4
    assert instance["data"]["customers"][0]["demand"] == 2
    sample = study["scenarios"][-1]
    assert exp.modify(instance, sample, 10) == exp.modify(instance, sample, 10)
    draws = [exp.modify(instance, sample, seed)[1][0]["after"] for seed in range(10)]
    assert set(draws) == {2, 3, 4}


@pytest.mark.parametrize("family,expected,baseline", [("b", 18, 22), ("d", 21, 23)])
def test_experiment_uses_production_backend_and_paired_inputs(tmp_path, family, expected, baseline):
    study = plan(family)
    study["scenarios"] = study["scenarios"][:1]
    study["repetitions"] = 1
    assert invoke(tmp_path, study) == 0
    result = artifact("check")
    assert result["state"] == "ok"
    assert result["comparisons"][0]["mean_improvement"] == baseline - expected
    a, b = rows("check")
    assert (a["status"], int(a["objective"])) == ("feasible", baseline)
    assert (b["status"], int(b["objective"])) == ("optimal", expected)
    assert a["seed"] == b["seed"] == str(study["base_seed"])
    assert a["instance_sha256"] == b["instance_sha256"]
    trial = json.loads(Path(b["result_path"]).read_text("utf-8"))
    assert Path(trial["backend_path"]).name == "solve_result.json"
    native = json.loads(Path(trial["backend_path"]).read_text("utf-8"))
    assert native["native_status"] == "OPTIMAL"
    baseline_trial = json.loads(Path(a["result_path"]).read_text("utf-8"))
    assert result["environment"]["evaluation_mode"] == "reoptimize"
    assert trial["scenario_seed"] == baseline_trial["scenario_seed"] == study["base_seed"]
    assert baseline_trial["solver_seed"] is None
    assert baseline_trial["solver_seed_source"] == "deterministic_baseline"
    assert trial["solver_seed"] == native["settings"].get("seed")
    if family == "b":
        assert trial["solver_seed"] == 0
        assert trial["solver_seed_source"] == "native_report"


def test_infeasible_is_not_a_heuristic_feasibility_claim(tmp_path):
    study = plan("d")
    study["scenarios"] = study["scenarios"][-1:]
    assert invoke(tmp_path, study) == 0
    a, b = rows("check")
    assert (a["status"], b["status"]) == ("unknown", "infeasible")
    assert not a["objective"] and not b["objective"]
    assert artifact("check")["comparisons"][0]["matched_pairs"] == 0


def test_invalid_perturbation_is_logged(tmp_path):
    study = plan("d")
    study["scenarios"] = [{
        "id": "invalid", "kind": "ofat", "reason": "Changing supply alone violates balance.",
        "changes": [{"path": "/data/nodes/0/supply", "op": "add", "value": 1}],
    }]
    assert invoke(tmp_path, study) == 0
    assert artifact("check")["scenarios"][0]["input_error"]
    assert all(row["status"] == "input_error" for row in rows("check"))


def test_independent_script_permission_and_timeouts(tmp_path):
    study = plan("b")
    study["scenarios"] = study["scenarios"][:1]
    study["methods"] = [{"id": "exact", "kind": "script", "script": PREFIX + "small-facility-enum.py"}]
    study["repetitions"] = 1
    assert invoke(tmp_path, study) == 2
    assert invoke(tmp_path, study, "allowed", scripts=True) == 0
    assert float(rows("allowed")[0]["objective"]) == 18
    study["timeout_seconds"] = 0.0001
    assert invoke(tmp_path, study, "timed", scripts=True) == 0
    row = rows("timed")[0]
    assert row["status"] == "timeout" and not row["objective"] and not row["returncode"]


def test_nonzero_script_exit_is_recorded(tmp_path):
    study = plan("d")
    study["scenarios"] = study["scenarios"][:1]
    study["methods"] = [{"id": "script", "kind": "script", "script": PREFIX + "small-facility-enum.py"}]
    assert invoke(tmp_path, study, scripts=True) == 0
    row = rows("check")[0]
    assert row["status"] == "solver_error" and row["returncode"] == "2"
    assert not row["objective"]


@pytest.mark.parametrize("method", ["morris", "sobol"])
def test_sensitivity_known_ratio_and_design(method, tmp_path):
    study = plan(method)
    assert invoke(tmp_path, study, command="sensitivity", scripts=True) == 0
    manifest = artifact("check", "sensitivity_manifest.json")
    assert manifest["state"] == "ok", manifest["unresolved"]
    out = protocol.RUNS / "check"
    with (out / "sensitivity_indices.csv").open(encoding="utf-8", newline="") as f:
        x, y = list(csv.DictReader(f))
    if method == "morris":
        assert manifest["design_shape"] == [study["sample_size"] * 3, 2]
        assert float(x["mu_star"]) == pytest.approx(1)
        assert float(y["mu_star"]) == pytest.approx(2)
    else:
        assert manifest["design_shape"] == [study["sample_size"] * 4, 2]
        assert float(x["ST"]) == pytest.approx(.2, abs=.05)
        assert float(y["ST"]) == pytest.approx(.8, abs=.05)


def test_sensitivity_rejects_unjustified_independence(tmp_path):
    study = plan("sobol")
    study["independent"] = False
    assert invoke(tmp_path, study, command="sensitivity", scripts=True) == 2
    assert not (protocol.RUNS / "check").exists()



def test_reduced_capacity_invalidates_nominal_route_without_solving():
    from fixed_stress import evaluate

    study = plan("d")
    instance, _ = protocol.read_json(protocol.ROOT / study["instance"])
    fixed = {"flows": {"a-x": 3, "a-y": 1, "b-x": 0, "b-y": 2, "x-t": 3, "y-t": 3, "x-y": 0}}
    nominal = evaluate(instance, fixed)
    assert not nominal.failed() and nominal.objective == 21
    scenario = next(case for case in study["scenarios"] if case["id"] == "edge-reduced")
    changed, _, error = exp.modify(instance, scenario, study["base_seed"])
    assert error is None
    stressed = evaluate(changed, fixed)
    assert stressed.failed()
    assert stressed.objective is None
    assert any(issue["location"] == "solution.flows.x-t" for issue in stressed.issues)
