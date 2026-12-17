"""Shared serialization, schema checks and run evidence for the project CLI."""
from datetime import datetime
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
RUN_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


class Invalid(ValueError):
    """Invalid or inconsistent project input."""


@lru_cache
def validator(name):
    if not RUN_ID.fullmatch(name):
        raise Invalid(f"Invalid schema name: {name}")
    path = ROOT / "schemas" / f"{name}.schema.json"
    if not path.is_file():
        raise Invalid(f"Unknown schema: {name}")
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def validate(schema_name, payload):
    error = next(validator(schema_name).iter_errors(payload), None)
    if error is not None:
        if error.context:
            depth = max(len(item.absolute_path) for item in error.context)
            if depth:
                error = next(item for item in error.context if len(item.absolute_path) == depth)
        raise Invalid(f"{schema_name} {error.json_path}: {error.message}")


def _snapshot(path):
    path = Path(path).resolve(strict=True)
    data = path.read_bytes()
    label = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
    reference = {"path": label.as_posix(), "sha256": sha256(data).hexdigest()}
    return data.decode("utf-8-sig"), reference


def read_text(path):
    return _snapshot(path)


def _unique_pairs(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise Invalid(f"Duplicate JSON object key: {key}")
        record[key] = value
    return record


def _invalid_constant(value):
    raise Invalid(f"Non-finite JSON number: {value}")


def read_json(path, schema_name=None):
    text, reference = _snapshot(path)
    record = json.loads(text, object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant)
    if schema_name is not None:
        validate(schema_name, record)
    return record, reference


def require_unique(items, label):
    ids = [item["id"] for item in items]
    if len(set(ids)) != len(ids):
        raise Invalid(f"Duplicate {label} ID")
    return set(ids)


def check_run_id(run_id):
    if not RUN_ID.fullmatch(run_id) or len(run_id) > 64:
        raise Invalid("Run ID must be lower-case kebab-case with up to 64 characters")


def envelope(run_id, case_id, state, inputs, unresolved=()):
    check_run_id(run_id)
    return {
        "schema_version": "1.0",
        "run_id": run_id,
        "case_id": case_id,
        "generated_at": datetime.now().astimezone().isoformat(timespec="milliseconds"),
        "state": state,
        "inputs": list(inputs),
        "unresolved": list(unresolved),
    }


def write_run(run_id, files):
    check_run_id(run_id)
    output = RUNS / run_id
    if RUNS.resolve() != RUNS or output.resolve() != output:
        raise Invalid("Run directory must not be redirected by a filesystem link")
    for name in files:
        if not re.fullmatch(r"[a-z][a-z0-9_-]*\.(?:json|md|txt)", name):
            raise Invalid(f"Invalid run artifact name: {name}")
    text = {
        name: value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)
        for name, value in files.items()
    }
    output.mkdir(parents=True, exist_ok=True)
    for name in files:
        path = output / name
        if path.exists() or path.is_symlink():
            raise Invalid(f"Artifact exists: {path}")
    written = []
    try:
        for name, value in text.items():
            path = output / name
            with path.open("x", encoding="utf-8", newline="\n") as file:
                written.append(path)
                file.write(value.rstrip("\n") + "\n")
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return output
