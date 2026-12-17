"""Decision comparisons use observed evidence, never a continuous fit."""
import csv
from decimal import Decimal
from itertools import product
import json

import pytest

import compare
import mcm
import protocol


def test_mixed_frontier_preserves_ties_and_identifies_a_witness():
    rows = [dict(method=str(i), status="feasible", cost=str(c), service=str(s))
            for i,(c,s) in enumerate([(1,2),(2,3),(1,2),(2,2),(1,1)])]
    rows.append(dict(method="big", status="optimal", cost="1.000000000000000000000000000001", service="2"))
    rows.append(dict(method="missing", status="feasible", cost="", service="6"))
    rows.append(dict(method="fail", status="infeasible", cost="-7", service="7"))
    compare.classify(rows, {"cost":"min","service":"max"})
    assert [r["comparison"] for r in rows] == (["nondominated"]*3 + ["dominated"]*3 +
                                              ["excluded_metric","excluded_status"])
    for row in rows[3:6]:
        witness = rows[int(row["dominated_by"])]
        assert Decimal(witness["cost"]) <= Decimal(row["cost"])
        assert Decimal(witness["service"]) >= Decimal(row["service"])


def test_frontier_agrees_with_direct_inequalities():
    points = list(product(range(4), repeat=3))
    rows = [dict(method=str(i), status="feasible", a=str(a), b=str(b), c=str(c))
            for i,(a,b,c) in enumerate(points) if a+b+c in (3,4)]
    compare.classify(rows, {"a":"min", "b":"min", "c":"min"})
    for row in rows:
        assert (row["comparison"] == "nondominated") == (sum(points[int(row["method"])]) == 3)


def test_intervals_and_missing_pairs():
    rows = []
    for k,value in reversed(list(enumerate([1,2,2,3,None,0,3,4,"NaN",1]))):
        rows.append(dict(method="B", status="fixed_feasible", price=str(k), benefit="2"))
        if value is not None:
            rows.append(dict(method="A", status="optimal", price=str(k), benefit=str(value)))
    groups = compare.classify(rows, {"benefit":"max"}, "price")
    result = list(compare.rank_intervals(groups,"benefit","max"))
    assert [r["relation"] for r in result] == ["right","tie","left","gap","right","left","gap","right"]
    assert [(r["first_sample"], r["last_sample"]) for r in result if r["samples"]==2] == [(1,2),(6,7)]
    assert [r["previous_opposite_sample"] for r in result if r["previous_opposite_sample"] != ""] == [5]


@pytest.mark.parametrize("bad", ["0,A,feasible,1,s1", "0,B,feasible,1,s2", "nan,B,feasible,1,s1"])
def test_reject_mismatched_comparisons(comparison_dir,bad):
    (comparison_dir/"in.csv").write_text("k,method,status,cost,seed\n0.0,A,feasible,4,s1\n"+bad+"\n")
    assert mcm.main(["compare","--input",(comparison_dir/"in.csv").relative_to(protocol.ROOT).as_posix(),"--min","cost","--parameter","k","--run-id","check"]) == 2
    assert not (protocol.RUNS/"check").exists()


def test_output_references_and_no_overwrite(comparison_dir):
    (comparison_dir/"in.csv").write_text("k,method,status,cost\n0,A,feasible,4\n0,B,feasible,6\n2,A,feasible,7\n2,B,feasible,6\n")
    argv = ["compare","--input",(comparison_dir/"in.csv").relative_to(protocol.ROOT).as_posix(),"--min","cost","--parameter","k","--rank-by","cost","--run-id","check"]
    assert mcm.main(argv) == 0
    out = protocol.RUNS/"check"
    evidence = json.loads((out/"comparison.json").read_text(encoding="utf-8"))
    assert evidence["input"] == compare.experiment.ref(comparison_dir/"in.csv")
    assert evidence["outputs"] == [compare.experiment.ref(out/f) for f in ("decisions.csv","ranking.csv")]
    with (out/"ranking.csv").open() as f:
        assert list(csv.DictReader(f))[-1]["previous_opposite_sample"] == "0"
    assert mcm.main(argv) == 2


def test_no_observed_candidates(comparison_dir):
    (comparison_dir/"in.csv").write_text("method,status,cost\nA,timeout,0\nB,feasible,inf\n")
    assert mcm.main(["compare","--input",(comparison_dir/"in.csv").relative_to(protocol.ROOT).as_posix(),"--min","cost","--run-id","empty"]) == 0
    report = json.loads((protocol.RUNS/"empty/comparison.json").read_text(encoding="utf-8"))
    assert report["coverage"] == "empty"
    assert report["counts"] == {"excluded_metric":1, "excluded_status":1}
