import copy
import json
from pathlib import Path

import pytest

import mcm
import model
import protocol

DEV = protocol.ROOT / "evals" / "dev"


def load_case(name):
    return json.loads((DEV / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def local_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(protocol, "RUNS", tmp_path / "runs")


@pytest.mark.parametrize("name", ["b-facility-basic", "d-flow-basic", "lp-bounded", "lp-unbounded"])
def test_valid_families(name):
    model.validate_instance(load_case(name))


@pytest.mark.parametrize("name,mutation,message", [
    ("b-facility-basic", lambda d: d["unit_costs"].pop(), "facilities as rows"),
    ("d-flow-basic", lambda d: d["nodes"][0].update(supply=100), "balance"),
    ("d-flow-basic", lambda d: d["arcs"][0].update(head="missing"), "endpoints"),
    ("lp-bounded", lambda d: d["objective"].pop(), "align"),
    ("lp-bounded", lambda d: d["variables"][0].update(lower=200, upper=1), "Reversed bounds"),
])
def test_model_rejects_semantic_errors(name, mutation, message):
    instance = copy.deepcopy(load_case(name))
    mutation(instance["data"])
    with pytest.raises(protocol.Invalid, match=message):
        model.validate_instance(instance)


def test_pending_and_fixture_are_distinct():
    command = ["model", "--instance", str(DEV / "b-facility-basic.json"), "--run-id"]
    assert mcm.main([*command, "pending"]) == 0
    assert mcm.main([*command, "approved", "--dev-fixture"]) == 0
    pending, _ = protocol.read_json(protocol.RUNS / "pending" / "model.json", "model")
    approved, _ = protocol.read_json(protocol.RUNS / "approved" / "model.json", "model")
    assert pending["state"] == "partial"
    assert pending["approval"]["status"] == "pending"
    assert approved["state"] == "ok"
    assert approved["approval"]["status"] == "development_fixture"
    assert "客户" in (protocol.RUNS / "approved" / "model_spec.md").read_text("utf-8")


def test_requires_all_hard_links_for_approval():
    case = "b-facility-basic"
    assert mcm.main(["analyze", "--source", str(DEV / f"{case}.md"), "--draft",
                     str(DEV / f"{case}-requirements-input.json"), "--run-id", "review-case"]) == 0
    command = ["model", "--instance", str(DEV / f"{case}.json"), "--requirements",
               str(protocol.RUNS / "review-case" / "requirements.json"), "--dev-fixture"]
    assert mcm.main([*command, "--run-id", "unmapped"]) == 2
    assert mcm.main([*command, "--run-id", "mapped", "--draft", str(DEV / f"{case}-model-input.json")]) == 0
    result, _ = protocol.read_json(protocol.RUNS / "mapped" / "model.json")
    assert len(result["inputs"]) == 3
    assert set(id_ for link in result["links"] for id_ in link["requirement_ids"]) >= {"C1", "C2", "C3"}


def test_cannot_mark_external_case_as_fixture(tmp_path):
    path = tmp_path / "copied.json"
    path.write_text(json.dumps(load_case("b-facility-basic")), encoding="utf-8")
    assert mcm.main(["model", "--instance", str(path), "--dev-fixture", "--run-id", "wrong"]) == 2
