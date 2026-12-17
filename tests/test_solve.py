import json

import pytest

import mcm
import protocol
import solve

DEV = protocol.ROOT / "evals/dev"
EXPECTED = json.loads((DEV / "expected.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def fresh_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(protocol, "RUNS", tmp_path / "runs")


def build(case, run_id="model", approved=True):
    flags = ["--dev-fixture"] if approved else []
    assert mcm.main(["model", "--instance", str(DEV / f"{case}.json"), "--run-id", run_id, *flags]) == 0
    return protocol.RUNS / run_id / "model.json"


def execute(model, run_id="solve", flags=(), exit_code=0):
    assert mcm.main(["solve", "--model", str(model), "--run-id", run_id, *flags]) == exit_code
    path = protocol.RUNS / run_id / "solve_result.json"
    result, _ = protocol.read_json(path, "solve")
    log = path.with_name("solver-log.txt").read_text(encoding="utf-8")
    assert log.strip()
    return result


@pytest.mark.parametrize("case", sorted(EXPECTED))
def test_native_solution_outcomes(case):
    result = execute(build(case))
    expected = EXPECTED[case]
    assert result["outcome"] == expected["status"]
    assert result["objective"] == expected.get("objective")
    assert result["engine_version"]
    assert result["inputs"][0]["path"].endswith("/model.json")
    if result["outcome"] == "optimal":
        assert result["solution"] is not None
        assert result["relative_gap"] == 0
    else:
        assert result["solution"] is None


def test_pending_and_missing_model_are_input_errors(tmp_path):
    pending = execute(build("b-facility-basic", approved=False), exit_code=2)
    assert pending["outcome"] == "input_error"
    assert pending["solution"] is None
    missing = execute(tmp_path / "missing.json", "missing", exit_code=2)
    assert missing["outcome"] == "input_error"
    assert missing["native_status"] is None


def test_tool_unavailable(monkeypatch):
    model = build("d-flow-basic")

    def missing_library(*args):
        raise ImportError("test simulates missing distribution")

    monkeypatch.setitem(solve.BACKENDS, "min-cost-flow", missing_library)
    result = execute(model, exit_code=2)
    assert result["outcome"] == "tool_unavailable"
    assert result["state"] == "blocked"
    assert result["objective"] is None


def test_native_status_semantics():
    assert solve.normalize("facility-location", "FEASIBLE") == ("feasible", "search_stopped")
    assert solve.normalize("facility-location", "UNKNOWN") == ("unknown", "unconfirmed_stop_reason")
    assert solve.normalize("linear-program", "1", "Time limit reached") == ("timeout", "time_limit")
    assert solve.normalize("linear-program", "1", "iteration limit") == ("unknown", "iteration_or_other_limit")
    assert solve.normalize("linear-program", "3")[0] == "unbounded"


def test_time_limit_only_where_supported():
    flow = execute(build("d-flow-basic", "model-flow"), "flow", ("--time-limit", "0.001"), exit_code=2)
    assert flow["outcome"] == "input_error"
    cp_sat = execute(build("b-facility-basic", "model-cp"), "cp", ("--time-limit", "0.000000000001"))
    assert cp_sat["outcome"] == "unknown"
    assert cp_sat["native_status"] == "UNKNOWN"
    assert cp_sat["solution"] is None
