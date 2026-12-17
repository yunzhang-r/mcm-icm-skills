import argparse
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path

import pytest

import data_research as data
import protocol

FIXTURES = protocol.ROOT / "evals" / "dev" / "phase3-data"


@pytest.fixture(autouse=True)
def scratch(monkeypatch, tmp_path):
    monkeypatch.setattr(protocol, "RUNS", tmp_path)


def run(path, run_id):
    parser = argparse.ArgumentParser()
    data.register(parser.add_subparsers())
    args = parser.parse_args(["data", "--plan", str(path), "--run-id", run_id])
    assert args.handler(args) == 0
    output = protocol.RUNS / run_id
    manifest, _ = protocol.read_json(output / "data_manifest.json", "data-manifest")
    return output, manifest


def test_dirty_bd_data_is_normalized_with_fingerprints():
    output, result = run(FIXTURES / "plan.json", "clean-bd")
    assert result["state"] == "partial" and "external-observations: search pending" in result["unresolved"]
    assert [item["classification"] for item in result["sources"]] == ["synthetic", "synthetic"]
    b, d = result["datasets"]
    assert b["rows_before"] == 5 and b["rows_after"] == 3
    assert d["rows_before"] == 9 and d["rows_after"] == 7
    for item in [b, d]:
        assert item["rejected_rows"] == item["duplicates_removed"] == 1
        assert item["rows_before"] == item["rows_after"] + item["rejected_rows"] + item["duplicates_removed"]
        assert sha256(Path(item["output"]["path"]).read_bytes()).hexdigest() == item["output"]["sha256"]
    assert b["columns"][1]["outlier_count"] == 1
    assert b["columns"][2]["imputed_count"] == 1
    assert d["columns"][3]["missing_count"] == 1
    tables = ([dict(row) for row in csv.DictReader(StringIO((output / f"cleaned_data/{item['id']}.csv").read_text("utf-8")))]
              for item in [b, d])
    b_rows, d_rows = tables
    for row in b_rows:
        for key in ("capacity", "opening_cost"):
            row[key] = int(row[key])
    for row in d_rows:
        for key in ("capacity", "unit_cost"):
            row[key] = int(row[key])
    raw_b = json.loads((FIXTURES.parent / "b-facility-basic.json").read_text("utf-8"))
    raw_d = json.loads((FIXTURES.parent / "d-flow-basic.json").read_text("utf-8"))
    assert b_rows == raw_b["data"]["facilities"]
    assert d_rows == raw_d["data"]["arcs"]
    assert result["bibliography"][0]["verification"] == "metadata_matched"
    assert "@article{Herman2017," in (output / "references.bib").read_text("utf-8")


def test_repeated_outputs_have_matching_csv_content():
    _, first = run(FIXTURES / "plan.json", "first")
    _, second = run(FIXTURES / "plan.json", "second")
    assert [item["output"]["sha256"] for item in first["datasets"]] == [
        item["output"]["sha256"] for item in second["datasets"]
    ]


def test_mismatch_is_recorded_and_excluded_from_bib(tmp_path):
    plan, _ = protocol.read_json(FIXTURES / "plan.json")
    plan["bibliography"][0]["year"] = 2018
    plan["bibliography"][0]["uses"] = [{"claim": "This work verifies our new optimization model."}]
    path = tmp_path / "mismatched.json"
    path.write_text(json.dumps(plan), "utf-8")
    output, manifest = run(path, "mismatch")
    citation = manifest["bibliography"][0]
    assert citation["verification"] == "metadata_mismatch"
    assert citation["claim_status"] == "manual_check_required"
    assert "year" in citation["details"]
    assert "Herman2017" not in (output / "references.bib").read_text("utf-8")


def test_key_conflict_and_wrong_integer_conversion_refuse():
    config = json.loads((FIXTURES / "plan.json").read_text("utf-8"))["datasets"][0]
    header = ["id", "capacity", "opening_cost"]
    rows = [{"id": "site-a", "capacity": "4000", "opening_cost": "6"},
            {"id": "site-a", "capacity": "5000", "opening_cost": "6"}]
    with pytest.raises(protocol.Invalid, match="conflicting key"):
        data.clean_table(config, header, rows)
    rows[0]["capacity"] = "999.9"
    with pytest.raises(protocol.Invalid, match="integer precision"):
        data.clean_table(config, header, rows[:1])


def workbook_bytes(value):
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Capacity"
    sheet.append(["id", "capacity", "opening_cost"])
    sheet.append(["site-a", value, 6])
    buffer = BytesIO()
    book.save(buffer)
    book.close()
    return buffer.getvalue()


def test_excel_values_are_read_without_formula_evaluation():
    path = Path("fixture.xlsx")
    header, rows = data._table(path, workbook_bytes(4000), "Capacity")
    assert rows == [{"id": "site-a", "capacity": 4000, "opening_cost": 6}]
    table = json.loads((FIXTURES / "plan.json").read_text("utf-8"))["datasets"][0]
    csv_text, counts = data.clean_table(table, header, rows)
    assert counts["rows_after"] == 1 and "site-a,4,6" in csv_text
    with pytest.raises(protocol.Invalid, match="formula present"):
        data._table(path, workbook_bytes("=2000+2000"), "Capacity")


def test_source_boundary_and_ragged_input(tmp_path, monkeypatch):
    # Check the boundary even for ZIP downloads without Git metadata.
    monkeypatch.setattr(protocol, "ROOT", tmp_path.resolve())
    (tmp_path / ".private").mkdir()
    (tmp_path / ".private" / "data.csv").write_text("id\n1\n", encoding="utf-8")
    with pytest.raises(protocol.Invalid, match="hidden"):
        data._local_path(".private/data.csv")
    with pytest.raises(protocol.Invalid, match="incorrect field count"):
        data._table(Path("test.csv"), b"id,capacity\nsite-a\n", None)


def test_unknown_source_cannot_produce_partial_package(tmp_path):
    config = json.loads((FIXTURES / "plan.json").read_text("utf-8"))
    config["datasets"][0]["source_id"] = "unknown-source"
    plan = tmp_path / "invalid.json"
    plan.write_text(json.dumps(config), "utf-8")
    with pytest.raises(protocol.Invalid, match="unknown source"):
        run(plan, "unknown-source")
    assert not (tmp_path / "unknown-source").exists()
