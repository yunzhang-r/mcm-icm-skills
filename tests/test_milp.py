import json
from pathlib import Path

import pytest

import mcm
import milp
import protocol

CASE = protocol.ROOT / "evals/dev/phase3-milp/set-cover.json"


@pytest.fixture(autouse=True)
def local_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(protocol, "RUNS", tmp_path / "runs")


def result(run, name="solve_result"):
    return json.loads((protocol.RUNS / run / f"{name}.json").read_text(encoding="utf-8"))


def test_general_set_cover():
    assert mcm.main(["milp", "--instance", str(CASE), "--dev-fixture", "--run-id", "solve"]) == 0
    solved = result("solve")
    assert solved["outcome"] == "optimal" and solved["objective"] == 5
    assert solved["solution"]["values"] == {"a": 0, "b": 1, "c": 1, "d": 0}
    assert mcm.main(["review-milp", "--instance", str(CASE), "--result",
                     str(protocol.RUNS / "solve/solve_result.json"), "--run-id", "review"]) == 0
    report = result("review", "review")
    assert report["verdict"] == "pass"
    assert report["checks"]["optimality_or_infeasibility"]["examined"] == 16


def test_unapproved_returns_input_error():
    assert mcm.main(["milp", "--instance", str(CASE), "--run-id", "reject"]) == 2
    assert result("reject")["outcome"] == "input_error"


def test_mixed_max_direction_and_limited_independent_evidence(tmp_path):
    instance = {
        "schema_version": "1.0", "case_id": "mixed-max", "kind": "mixed-integer-linear",
        "data": {
            "sense": "max", "variables": [{"id": "x", "lower": 0, "upper": 2, "integer": True},
                                         {"id": "y", "lower": 0, "upper": 1.5, "integer": False}],
            "objective": [1, 0.5],
            "constraints": [{"id": "cap", "coefficients": [1, 1], "sense": "le", "rhs": 3}],
        },
    }
    file = tmp_path / "mixed.json"
    file.write_text(json.dumps(instance), encoding="utf-8")
    approval = ["--approved-by", "synthetic test fixture", "--approval-note", "approved test model"]
    assert mcm.main(["milp", "--instance", str(file), "--run-id", "mixed", *approval]) == 0
    assert result("mixed")["objective"] == 2.5
    solved = protocol.RUNS / "mixed/solve_result.json"
    assert mcm.main(["review-milp", "--instance", str(file), "--result", str(solved), "--run-id", "review"]) == 0
    assert result("review", "review")["verdict"] == "partial"


def test_report_detects_nonoptimal_incumbent():
    assert mcm.main(["milp", "--instance", str(CASE), "--dev-fixture", "--run-id", "solve"]) == 0
    solved = result("solve")
    solved.update(solution={"values": {"a": 1, "b": 1, "c": 0, "d": 0}}, objective=7)
    fake = protocol.RUNS / "solve/fake.json"
    fake.write_text(json.dumps(solved), encoding="utf-8")
    assert mcm.main(["review-milp", "--instance", str(CASE), "--result", str(fake), "--run-id", "audit"]) == 2
    assert any(i["location"] == "outcome" for i in result("audit", "review")["issues"])


def test_fractional_rhs_is_exact_during_finite_enumeration():
    data = {"sense": "min", "variables": [{"id": "x", "lower": 0, "upper": 2, "integer": True}],
            "objective": [0.1],
            "constraints": [{"id": "exact", "coefficients": [0.1], "sense": "ge", "rhs": 0.2}]}
    verdict = milp._enum(data)
    assert verdict == {"method": "bounded_integer_enumeration", "complete": True,
                       "examined": 3, "feasible_count": 1, "best": 0.2}
