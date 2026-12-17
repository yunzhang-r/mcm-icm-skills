"""Trace a sweep from the comparison through the figure and written decision."""
import csv
import json

import pytest

import decision_example
import decision_plot
import experiment
import mcm
import protocol


@pytest.fixture
def comparison(comparison_dir):
    source = (protocol.ROOT / "evals/dev/split-fee.csv").read_bytes()
    (comparison_dir/"case.csv").write_bytes(source)
    assert mcm.main(["compare","--input",(comparison_dir/"case.csv").relative_to(protocol.ROOT).as_posix(),"--parameter","fee","--min","cost",
                     "--min","split_orders","--rank-by","cost","--run-id","baseline"]) == 0
    return protocol.RUNS/"baseline/comparison.json"


def test_demo_rejects_changed_row(comparison):
    _, rows = decision_plot.read_table(comparison)
    assert decision_example.prove(rows) == dict(Plans=19,SharedCost=11,WholeCost=16,FeeTie=5)
    rows[0]["cost"] = "17"
    with pytest.raises(ValueError,match="does not match"):
        decision_example.prove(rows)


@pytest.mark.parametrize("target", ["case.csv","runs/baseline/decisions.csv"])
def test_stale_result_cannot_be_plotted(comparison,comparison_dir,target):
    with (comparison_dir/target).open("a") as f:
        f.write("\n")
    with pytest.raises(ValueError, match="Source changed"):
        decision_plot.read_table(comparison)


def test_changed_inputs_require_new_figure(comparison,comparison_dir):
    # One method unavailable at a sampled fee. Do not draw a point for it.
    source = comparison_dir/"case.csv"
    with source.open() as f:
        rows = list(csv.DictReader(f))
    rows[3]["status"]="unknown"
    source.write_text(experiment.csv_text(rows, list(rows[0])), encoding="utf-8")
    assert mcm.main(["compare","--input",(comparison_dir/"case.csv").relative_to(protocol.ROOT).as_posix(),"--min","cost","--parameter","fee",
                     "--run-id","changed"]) == 0
    out = experiment.output_directory("plot")
    decision_plot.render(protocol.RUNS/"changed/comparison.json",out,"Fee (units)","Cost (units)","cost")
    info = json.loads((out/"figure_source.json").read_text(encoding="utf-8"))
    assert info["observations"] == 11 and info["gaps"] == 1
    for ref in info["files"]:
        assert experiment.ref(experiment.ROOT/ref["path"]) == ref
    assert "Cost (units)" in (out/"comparison.svg").read_text(encoding="utf-8")
