"""Fixtures exercise independent evidence checks and intentional contradictions."""
import argparse
import csv
from hashlib import sha256
import json
from types import SimpleNamespace

import pytest

import data_research
import protocol
import review_phase3


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, indent=2)
    path.write_text(value, encoding="utf-8")
    return path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def ref(path):
    return {"path": path.as_posix(), "sha256": sha256(path.read_bytes()).hexdigest()}


@pytest.fixture(autouse=True)
def output_root(monkeypatch, tmp_path):
    monkeypatch.setattr(protocol, "RUNS", tmp_path / "runs")


def audit(path, command, *, verdict):
    parser = argparse.ArgumentParser()
    review_phase3.register(parser.add_subparsers(required=True))
    args = parser.parse_args([command, "--manifest", str(path), "--run-id", "verification", "--source-root", str(path.parent)])
    assert args.handler(args) == (2 if verdict == "fail" else 0)
    result = read(protocol.RUNS / "verification/review.json")
    assert result["verdict"] == verdict
    return result


@pytest.fixture
def data_manifest():
    plan = protocol.ROOT / "evals/dev/phase3-data/plan.json"
    assert data_research.run(SimpleNamespace(plan=plan, run_id="prepared")) == 0
    return protocol.RUNS / "prepared/data_manifest.json"


def test_data_real_workflow_recomputed(data_manifest):
    result = audit(data_manifest, "review-data", verdict="partial")
    tables = result["checks"]["datasets"]
    assert tables["b-facilities"] == {"rows_before": 5, "rows_after": 3, "rejected_rows": 1, "duplicates_removed": 1}
    assert tables["d-arcs"]["rows_after"] == 7
    assert {issue["location"] for issue in result["issues"]} == {"data.searches"}


@pytest.mark.parametrize(("kind", "location"), [
    ("fake-source", "datasets.b-facilities.source_id"),
    ("wrong-unit", "datasets.b-facilities.capacity.unit"),
    ("wrong-row", "datasets.b-facilities.output."),
    ("wrong-doi", "bibliography.Herman2017"),
])
def test_data_defects(data_manifest, kind, location):
    value = read(data_manifest)
    table = value["datasets"][0]
    if kind == "fake-source":
        table["source_id"] = "falsely-claimed"
    elif kind == "wrong-unit":
        table["columns"][1]["factor"] = 0.01
    elif kind == "wrong-doi":
        value["bibliography"][0]["doi"] = "10.21105/joss.00123"
    else:
        target = protocol.ROOT / table["output"]["path"]
        table["output"] = ref(write(target, target.read_text("utf-8").replace("6,6", "9,6").replace("8,5", "9,5")))
        rows = target.read_text("utf-8").splitlines()
        fields = rows[1].split(",")
        fields[1] = "999"
        rows[1] = ",".join(fields)
        table["output"] = ref(write(target, "\n".join(rows) + "\n"))
    result = audit(write(data_manifest, value), "review-data", verdict="fail")
    assert any(item["location"].startswith(location) for item in result["issues"])


@pytest.fixture
def experiment_manifest(tmp_path):
    bundle = tmp_path / "experiment"
    instance = {
        "schema_version": "1.0", "case_id": "phase3-review-flow", "kind": "min-cost-flow",
        "data": {"nodes": [{"id": "a", "supply": 1}, {"id": "b", "supply": 0}, {"id": "c", "supply": -1}],
                 "arcs": [{"id": "ab", "tail": "a", "head": "b", "capacity": 1, "unit_cost": 1},
                          {"id": "bc", "tail": "b", "head": "c", "capacity": 1, "unit_cost": 1},
                          {"id": "ac", "tail": "a", "head": "c", "capacity": 1, "unit_cost": 4}]},
    }
    original = ref(write(bundle / "raw.json", instance))
    scenario = ref(write(bundle / "instance.json", instance))
    plan = {
        "schema_version": "1.0", "case_id": instance["case_id"], "instance": original["path"],
        "approval": {"status": "development_fixture", "by": None, "note": "Synthetic test"},
        "methods": [{"id": "greedy", "kind": "baseline"}, {"id": "exact", "kind": "phase2"}],
        "repetitions": 1, "base_seed": 19, "timeout_seconds": 10,
        "scenarios": [{"id": "base", "kind": "base", "reason": "fixed synthetic baseline", "changes": []}],
    }
    plan_ref = ref(write(bundle / "experiment_plan.json", plan))
    rows, claims, trial_refs, report_lines = [], [], [], []
    for name, status, obj, flows in (("greedy", "feasible", 4, {"ab": 0, "bc": 0, "ac": 1}),
                                     ("exact", "optimal", 2, {"ab": 1, "bc": 1, "ac": 0})):
        trial = {"scenario_id": "base", "method": name, "repetition": 1, "seed": 19,
                 "outcome": status, "objective": obj, "solution": {"flows": flows},
                 "duration_seconds": 0.02, "returncode": 0, "detail": "synthetic case",
                 "instance_sha256": scenario["sha256"], "backend_path": None}
        item = ref(write(bundle / name / "trial.json", trial))
        trial_refs.append(item)
        rows.append({key: trial[key] for key in review_phase3.METRICS_HEADINGS if key in trial}
                    | {"status": status, "result_path": item["path"]})
        claims.append({"scenario_id": "base", "method": name, "status": status,
                       "count": 1, "mean_objective": obj})
        report_lines.append(f"- base／{name}，状态 {status}，次数 1，有记录的平均目标为 {obj}。")
    report_lines.append("- base，exact 对 greedy，配对 1／1，平均改进为 2。")
    report = ref(write(bundle / "experiment_report.md", "\n".join(report_lines)))
    metric_path = bundle / "metrics.csv"
    with metric_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=review_phase3.METRICS_HEADINGS)
        writer.writeheader()
        writer.writerows(rows)
    manifest = protocol.envelope("synthetic-experiment", instance["case_id"], "ok", [plan_ref, original])
    manifest.update(protocol="experiment/1.0", plan=plan_ref, metrics=ref(metric_path), methods=plan["methods"],
                    scenarios=[{"scenario_id": "base", "repetition": 1, "seed": 19, "instance": scenario,
                                "changes": [], "input_error": None}],
                    claims=claims, comparisons=[{"scenario_id": "base", "reference_method": "greedy", "candidate_method": "exact",
                                                "paired_attempts": 1, "matched_pairs": 1, "mean_improvement": 2}],
                    results=trial_refs, outputs=[report], environment={})
    return write(bundle / "experiment_manifest.json", manifest)


def test_experiment_recomputed(experiment_manifest):
    result = audit(experiment_manifest, "review-experiment", verdict="pass")
    assert result["checks"]["trials"] == 2
    assert result["checks"]["status_counts"] == {"base/greedy/feasible": 1, "base/exact/optimal": 1}


@pytest.mark.parametrize(("kind", "location"), [
    ("metric", "experiment.metrics.base.1.exact"),
    ("fairness", "experiment.metrics.base.1.exact.pair"),
    ("claim", "experiment.claims.base/exact/optimal"),
    ("comparison", "experiment.comparisons.base.greedy.exact"),
    ("report", "experiment.report"),
    ("hidden-scenario-change", "experiment.scenarios.base.1"),
])
def test_experiment_defects(experiment_manifest, kind, location):
    manifest = read(experiment_manifest)
    if kind in {"metric", "fairness"}:
        path = protocol.ROOT / manifest["metrics"]["path"]
        text = path.read_text("utf-8")
        if kind == "metric":
            text = text.replace("optimal,2,", "optimal,1,")
        else:
            text = text.replace("base,exact,1,19,", "base,exact,1,20,")
        manifest["metrics"] = ref(write(path, text))
    elif kind == "claim":
        manifest["claims"][1]["mean_objective"] = 100
    elif kind == "comparison":
        manifest["comparisons"][0]["mean_improvement"] = -2
    elif kind == "hidden-scenario-change":
        source = protocol.ROOT / manifest["scenarios"][0]["instance"]["path"]
        value = read(source)
        value["data"]["arcs"][0]["capacity"] = 2
        manifest["scenarios"][0]["instance"] = ref(write(source, value))
    else:
        path = protocol.ROOT / manifest["outputs"][0]["path"]
        manifest["outputs"][0] = ref(write(path, path.read_text("utf-8").replace("改进为 2", "改进为 200")))
    result = audit(write(experiment_manifest, manifest), "review-experiment", verdict="fail")
    assert any(item["location"].startswith(location) for item in result["issues"])


def test_morris_independent_point_formula_and_design_guard():
    x = [[0, 1], [2 / 3, 1], [2 / 3, 1 / 3], [1, 1], [1 / 3, 1], [1 / 3, 1 / 3]]
    values = [2 * a - b for a, b in x]
    result = review_phase3._morris_indices(x, values, ["a", "b"], [(0, 1), (0, 1)], 4)
    assert result["a"]["mu"] == pytest.approx(2)
    assert result["b"]["mu_star"] == pytest.approx(1)
    x[1][1] = 0
    with pytest.raises(protocol.Invalid, match="轨迹"):
        review_phase3._morris_indices(x, values, ["a", "b"], [(0, 1), (0, 1)], 4)


def test_sobol_first_and_total_for_single_active_input():
    x = [[0, 0], [1, 0], [0, 1], [1, 1], [1, 1], [0, 1], [1, 0], [0, 0]]
    assert review_phase3._sobol_indices(x, [a for a, _ in x], ["a", "b"]) == {
        "a": {"S1": 2.0, "ST": 2.0}, "b": {"S1": 0.0, "ST": 0.0},
    }
