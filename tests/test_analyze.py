"""Check analyzer handoff artifacts and source preconditions without a model."""
from argparse import ArgumentParser
from hashlib import sha256
import json

import pytest

import analyze
import protocol


def _cli_args(case_id, run_id, draft=None, source=None):
    base = protocol.ROOT / "evals" / "dev"
    parser = ArgumentParser()
    analyze.register(parser.add_subparsers(required=True))
    return parser.parse_args([
        "analyze",
        "--source", str(source if source is not None else base / f"{case_id}.md"),
        "--draft", str(draft if draft is not None else base / f"{case_id}-requirements-input.json"),
        "--run-id", run_id,
    ])


def _draft_copy(tmp_path, case_id, mutate):
    original = protocol.ROOT / "evals" / "dev" / f"{case_id}-requirements-input.json"
    draft, _ = protocol.read_json(original, "requirements-input")
    mutate(draft)
    output = tmp_path / "draft.json"
    output.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    return output


@pytest.mark.parametrize("case_id", ("b-facility-basic", "d-flow-basic"))
def test_anchors_and_input_hashes(tmp_path, monkeypatch, case_id):
    monkeypatch.setattr(protocol, "RUNS", tmp_path.resolve())
    args = _cli_args(case_id, "analysis-test")
    assert args.handler(args) == 0
    output = tmp_path / args.run_id
    result, _ = protocol.read_json(output / "requirements.json", "requirements")
    assert result["state"] == "ok"
    assert result["case_id"] == case_id
    assert result["inputs"][0]["sha256"] == sha256(args.source.read_bytes()).hexdigest()
    assert result["inputs"][1]["sha256"] == sha256(args.draft.read_bytes()).hexdigest()
    lines = args.source.read_text(encoding="utf-8").splitlines()
    for item in result["subtasks"] + result["constraints"]:
        start, end = item["source"]["start"], item["source"]["end"]
        assert item["excerpt"] == "\n".join(lines[start - 1:end])
    assert result["subtasks"][0]["excerpt"] == lines[30]
    assert "验收" in (output / "requirements.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("blocking, expected", ((True, "blocked"), (False, "partial")))
def test_ambiguity_stays_open(tmp_path, monkeypatch, blocking, expected):
    monkeypatch.setattr(protocol, "RUNS", tmp_path.resolve())
    case = "b-facility-basic"
    question = "片区能否跨期拆分需求？"
    item = {"id": "A1", "question": question, "blocking": blocking}
    draft = _draft_copy(tmp_path, case, lambda record: record["ambiguities"].append(item))
    args = _cli_args(case, "ambiguity-test", draft)
    assert args.handler(args) == 0
    output = tmp_path / args.run_id
    result, _ = protocol.read_json(output / "requirements.json", "requirements")
    assert result["state"] == expected
    assert result["ambiguities"] == [item]
    assert result["unresolved"] == [f"A1 · {question}"]
    assert question in (output / "requirements.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("source_range, message", [
    ({"start": 33, "end": 34}, "outside"),
    ({"start": 5, "end": 3}, "outside"),
    ({"start": 2, "end": 2}, "only whitespace"),
])
def test_rejects_bad_source_ranges(tmp_path, monkeypatch, source_range, message):
    monkeypatch.setattr(protocol, "RUNS", tmp_path.resolve())
    case = "b-facility-basic"
    draft = _draft_copy(tmp_path, case, lambda record: record["subtasks"][0].update(source=source_range))
    args = _cli_args(case, "bad-range", draft)
    with pytest.raises(protocol.Invalid, match=message):
        args.handler(args)
    assert not (tmp_path / "bad-range").exists()


def test_duplicate_ids_across_classes(tmp_path, monkeypatch):
    monkeypatch.setattr(protocol, "RUNS", tmp_path.resolve())
    case = "b-facility-basic"

    def duplicate_id(record):
        record["constraints"][0]["id"] = record["subtasks"][0]["id"]

    args = _cli_args(case, "duplicate-id", _draft_copy(tmp_path, case, duplicate_id))
    with pytest.raises(protocol.Invalid, match="Duplicate requirement ID"):
        args.handler(args)
    assert not (tmp_path / "duplicate-id").exists()
