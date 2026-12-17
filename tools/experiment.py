"""Reproducible Phase 3 parameter experiments using Phase 2 or approved local backends."""
from collections import defaultdict
from copy import deepcopy
from importlib.metadata import PackageNotFoundError, version
from itertools import product
import csv
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import random
import re
from statistics import fmean
import subprocess
import sys
import time

import model
import protocol

ROOT = protocol.ROOT
OUTCOMES = {
    "optimal", "feasible", "local_optimum", "infeasible", "unbounded", "unknown",
    "timeout", "tool_unavailable", "input_error", "solver_error",
}
HAS_CANDIDATE = {"optimal", "feasible", "local_optimum", "timeout"}
FIELDS = (
    "scenario_id", "method", "repetition", "seed", "status", "objective",
    "duration_seconds", "returncode", "instance_sha256", "result_path",
)
PARAMETERS = {
    "facility-location": re.compile(
        r"/data/(facilities/\d+/(capacity|opening_cost)|customers/\d+/demand|unit_costs/\d+/\d+)\Z"
    ),
    "min-cost-flow": re.compile(r"/data/(arcs/\d+/(capacity|unit_cost)|nodes/\d+/supply)\Z"),
    "linear-program": re.compile(
        r"/data/(objective/\d+|constraints/\d+/(rhs|coefficients/\d+)|variables/\d+/(lower|upper))\Z"
    ),
}


def ref(path):
    path = path.resolve()
    name = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix()
    return {"path": name, "sha256": sha256(path.read_bytes()).hexdigest()}


def project_file(value, *, script=False):
    path = Path(value)
    if path.is_absolute() or path.drive or ".." in path.parts:
        raise protocol.Invalid("Expected a project-relative input path")
    path = (ROOT / path).resolve()
    if not path.is_relative_to(ROOT) or not path.is_file():
        raise protocol.Invalid(f"Project input is missing or outside the workspace: {value}")
    if script:
        location = path.relative_to(ROOT).parts[0]
        if path.suffix.casefold() != ".py" or location in {"materials", ".git", ".venv"}:
            raise protocol.Invalid("A script must be a reviewed project Python file outside materials and .venv")
    return path


def finite(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def write(path, data):
    with path.open("x", encoding="utf-8", newline="") as target:
        target.write(data)
    return path


def write_json(path, value):
    return write(path, json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def csv_text(rows, fields):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def output_directory(run_id):
    protocol.check_run_id(run_id)
    base = protocol.RUNS.resolve()
    out = base / run_id
    if out.is_symlink():
        raise protocol.Invalid("Run directory may not be a symlink")
    out.mkdir(parents=True, exist_ok=False)
    return out


def _check_plan(plan, instance, source, allow_scripts):
    if plan["case_id"] != instance["case_id"]:
        raise protocol.Invalid("Experiment and instance case IDs differ")
    protocol.require_unique(plan["methods"], "method")
    protocol.require_unique(plan["scenarios"], "scenario")
    if len(plan["scenarios"]) * plan["repetitions"] * len(plan["methods"]) > 128:
        raise protocol.Invalid("At most 128 trial-method runs are allowed per experiment")
    if not finite(plan["timeout_seconds"]):
        raise protocol.Invalid("Timeout must be finite")
    approval = plan["approval"]
    if not approval["note"].strip():
        raise protocol.Invalid("Approval note may not be blank")
    if approval["status"] == "approved" and not (approval["by"] or "").strip():
        raise protocol.Invalid("Approved experiment requires a named team approver")
    if approval["status"] == "development_fixture" and not source["path"].startswith("evals/dev/"):
        raise protocol.Invalid("A development fixture must originate under evals/dev")
    inputs = []
    for method in plan["methods"]:
        if method["kind"] == "script":
            if not allow_scripts:
                raise protocol.Invalid("Review the independent script first, then use --allow-scripts explicitly")
            if "script" not in method:
                raise protocol.Invalid(f"Missing independent script on method {method['id']}")
            inputs.append(ref(project_file(method["script"], script=True)))
        elif "script" in method:
            raise protocol.Invalid("Only script methods can specify a script")
        elif method["kind"] == "baseline" and instance["kind"] == "linear-program":
            raise protocol.Invalid("The built-in baselines cover facility location and min-cost flow")
    for scenario in plan["scenarios"]:
        changes = scenario["changes"]
        kind = scenario["kind"]
        if not scenario["reason"].strip():
            raise protocol.Invalid(f"Scenario {scenario['id']} requires a reason")
        if len({change["path"] for change in changes}) != len(changes):
            raise protocol.Invalid(f"Duplicate parameter path in scenario {scenario['id']}")
        if kind == "base" and changes or kind == "ofat" and len(changes) != 1:
            raise protocol.Invalid(f"Base needs zero changes and OFAT needs exactly one: {scenario['id']}")
        if kind == "stress" and not changes:
            raise protocol.Invalid(f"Stress scenario requires a change: {scenario['id']}")
        if any(change["op"] == "uniform" for change in changes) != (kind == "monte-carlo"):
            raise protocol.Invalid(f"Uniform sampling is limited to Monte Carlo scenarios: {scenario['id']}")
        for change in changes:
            value = change["value"]
            if change["op"] == "uniform":
                if not isinstance(value, list) or value[0] > value[1]:
                    raise protocol.Invalid("Uniform needs two ordered integer bounds")
            elif not finite(value):
                raise protocol.Invalid("Set, add and scale require a finite numeric value")
    return inputs


def _select_parameter(instance, pointer):
    if not PARAMETERS[instance["kind"]].fullmatch(pointer):
        raise protocol.Invalid(f"Path is outside the supported numeric parameters: {pointer}")
    parts = pointer.split("/")[1:]
    entry = instance
    try:
        for piece in parts[:-1]:
            entry = entry[int(piece) if isinstance(entry, list) else piece]
        key = int(parts[-1]) if isinstance(entry, list) else parts[-1]
        value = entry[key]
    except (KeyError, IndexError, TypeError) as error:
        raise protocol.Invalid(f"Parameter path not found: {pointer}") from error
    if not finite(value):
        raise protocol.Invalid(f"Cannot perturb a nonnumeric bound or value: {pointer}")
    return entry, key, value


def modify(instance, scenario, seed):
    transformed = deepcopy(instance)
    changes = []
    rng = random.Random(seed)
    try:
        for change in scenario["changes"]:
            path = change["path"]
            entry, key, old = _select_parameter(transformed, path)
            operation, value = change["op"], change["value"]
            if operation == "uniform":
                new = rng.randint(*value)
            elif operation == "scale":
                new = old * value
            elif operation == "add":
                new = old + value
            else:
                new = value
            if not finite(new):
                raise protocol.Invalid(f"Nonfinite value at {path}")
            if instance["kind"] != "linear-program":
                new = round(new)
            entry[key] = new
            changes.append({"path": path, "before": old, "after": new})
        model.validate_instance(transformed)
    except (protocol.Invalid, OverflowError) as error:
        return transformed, changes, str(error)
    return transformed, changes, None


def _child_result(path, contents):
    if path.is_file():
        record, _ = protocol.read_json(path, "solve")
    else:
        record = json.loads(contents, parse_constant=protocol._invalid_constant,
                            object_pairs_hook=protocol._unique_pairs)
    if not isinstance(record, dict):
        raise protocol.Invalid("Expected a result JSON object")
    outcome = record.get("outcome")
    objective = record.get("objective")
    solution = record.get("solution")
    if outcome not in OUTCOMES:
        raise protocol.Invalid("Child result outcome is missing or unsupported")
    if objective is not None or solution is not None or outcome in {"optimal", "feasible", "local_optimum"}:
        if outcome not in HAS_CANDIDATE or not finite(objective) or not isinstance(solution, dict):
            raise protocol.Invalid("Child outcome and objective/solution do not agree")
    return outcome, objective, solution, record.get("detail") or record.get("termination") or "completed"


def _trial(out, method, seed, instance_file, model_file, timeout, invalid):
    start = time.perf_counter()
    kind = method["kind"]
    expected = out / "backend" / "solve_result.json"
    outcome, objective, solution, code = "input_error", None, None, None
    detail = invalid or "completed"
    stdout = stderr = ""
    solver_seed, seed_source = None, "not_run"
    if not invalid:
        if kind == "phase2":
            command = [sys.executable, "-B", str(ROOT / "tools/experiment_backend.py"),
                       "phase2", str(model_file), str(out)]
        elif kind == "baseline":
            command = [sys.executable, "-B", str(ROOT / "tools/experiment_backend.py"),
                       "baseline", str(instance_file)]
        else:
            command = [sys.executable, "-B", str(project_file(method["script"], script=True)),
                       "--instance", str(instance_file), "--seed", str(seed)]
        try:
            result = subprocess.run(command, cwd=out, capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=timeout, check=False)
            stdout, stderr, code = result.stdout, result.stderr, result.returncode
            if kind == "baseline":
                seed_source = "deterministic_baseline"
            elif kind == "script":
                solver_seed, seed_source = seed, "external_argument"
            else:
                seed_source = "native_unreported"
            if kind == "script" and code != 0 or not expected.is_file() and code != 0:
                raise protocol.Invalid(f"Child returned nonzero exit code {code}")
            outcome, objective, solution, detail = _child_result(expected, stdout)
            if expected.is_file():
                native = protocol.read_json(expected, "solve")[0]["settings"].get("seed")
                if type(native) is int:
                    solver_seed, seed_source = native, "native_report"
        except subprocess.TimeoutExpired as error:
            outcome, detail = "timeout", f"Subprocess exceeded {timeout} s; no incumbent was received"
            stdout = (error.stdout or b"").decode("utf-8", "replace")
            stderr = (error.stderr or b"").decode("utf-8", "replace")
        except OSError as error:
            outcome, detail = "tool_unavailable", str(error)
        except (ValueError, TypeError) as error:
            outcome, objective, solution, detail = "solver_error", None, None, str(error)
    duration = time.perf_counter() - start
    backend_path = None
    if expected.is_file():
        backend_path = ref(expected)["path"]
    elif stdout and not invalid:
        write(out / "stdout.txt", stdout)
        backend_path = ref(out / "stdout.txt")["path"]
    if stderr:
        write(out / "stderr.txt", stderr)
    return {
        "outcome": outcome, "objective": objective, "solution": solution, "returncode": code,
        "duration_seconds": duration, "detail": str(detail), "backend_path": backend_path,
        "scenario_seed": seed, "solver_seed": solver_seed, "solver_seed_source": seed_source,
    }


def trial_model(run_id, changed, instance_reference, source, approval):
    record = protocol.envelope(run_id, changed["case_id"], "ok", [source, instance_reference])
    record.update(instance=changed, approval=approval, assumptions=[], links=[])
    protocol.validate("model", record)
    return record


def _claim_rows(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[(row["scenario_id"], row["method"], row["status"])].append(row)
    claims = []
    for (scenario, method, status), group in sorted(groups.items()):
        values = [r["objective"] for r in group if r["objective"] is not None]
        claims.append({"scenario_id": scenario, "method": method, "status": status, "count": len(group),
                       "mean_objective": fmean(values) if values else None})
    return claims


def _compare(plan, rows, maximize):
    methods = plan["methods"]
    baselines = [m["id"] for m in methods if m["kind"] == "baseline"] or [methods[0]["id"]]
    candidates = [m["id"] for m in methods if m["id"] not in baselines]
    index = {(r["scenario_id"], r["method"], r["repetition"]): r for r in rows}
    comparisons = []
    repeats = plan["repetitions"]
    for scenario in plan["scenarios"]:
        scenario_id = scenario["id"]
        for baseline, method in product(baselines, candidates):
            deltas = []
            for rep in range(1, repeats + 1):
                left = index[scenario_id, baseline, rep]
                right = index[scenario_id, method, rep]
                assert left["instance_sha256"] == right["instance_sha256"] and left["seed"] == right["seed"]
                if left["objective"] is not None and right["objective"] is not None:
                    delta = right["objective"] - left["objective"]
                    deltas.append(delta if maximize else -delta)
            comparisons.append({
                "scenario_id": scenario_id, "reference_method": baseline, "candidate_method": method,
                "paired_attempts": repeats, "matched_pairs": len(deltas),
                "mean_improvement": fmean(deltas) if deltas else None,
            })
    return comparisons


def _render_plan(plan):
    lines = ["# 实验计划", "", f"实例为 {plan['case_id']}。重复次数为 {plan['repetitions']}。"
             f"起始种子为 {plan['base_seed']}。每次子进程时限为 {plan['timeout_seconds']} 秒。", "",
             "同一情景和重复的各方法共用输入及情景种子。Phase 2 CP-SAT 使用自己的固定种子。"]
    for s in plan["scenarios"]:
        lines.extend(["", f"## {s['id']}", "", s["reason"], ""])
        lines.extend(f"- {c['path']} 使用 {c['op']}，值为 {c['value']}。" for c in s["changes"])
    return "\n".join(lines) + "\n"


def _render_report(claims, comparisons):
    text = ["# 实验报告", "", "## 按实际状态汇总", ""]
    text += [f"- {x['scenario_id']}／{x['method']}，状态 {x['status']}，"
             f"次数 {x['count']}，有记录的平均目标为 {x['mean_objective']}。" for x in claims]
    if comparisons:
        text.extend(["", "## 配对目标差", "",
                     "配对差以改进为正。仅对双方返回候选解的重复计算，保留有效对数。"])
    text += [f"- {c['scenario_id']}，{c['candidate_method']} 对 {c['reference_method']}，"
             f"配对 {c['matched_pairs']}／{c['paired_attempts']}，平均改进为 {c['mean_improvement']}。"
             for c in comparisons]
    text += ["", "同一确定性输入的多次运行可检查复现。取值范围与种子属于本次设计，"
             "不支持直接将样本结果外推为总体结论。"]
    return "\n".join(text) + "\n"


def _environment():
    packages = {}
    for name in ("numpy", "scipy", "ortools", "networkx"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    return {"python": sys.version.split()[0], "packages": packages, "seed_scope": "legacy seed column denotes scenario seed",
            "evaluation_mode": "reoptimize", "solver_seed_record": "trial.json"}


def _replay_source(plan_path, allow_scripts, dependencies):
    plan_argument = ref(plan_path)["path"]
    return (
        '"""Replay from the project root with a fresh run ID."""\n'
        "from hashlib import sha256\nfrom pathlib import Path\nimport subprocess\nimport sys\n"
        f"for artifact in {dependencies!r}:\n"
        '    current = sha256(Path(artifact["path"]).read_bytes()).hexdigest()\n'
        '    if current != artifact["sha256"]:\n'
        '        raise SystemExit(f"Replay input changed: {artifact[\'path\']}")\n'
        f"args = [sys.executable, 'tools/mcm.py', 'experiment', '--plan', {plan_argument!r}, "
        "'--run-id', sys.argv[1]]\n"
        + ("args.append('--allow-scripts')\n" if allow_scripts else "")
        + "raise SystemExit(subprocess.call(args))\n"
    )


def run(args):
    plan, plan_source = protocol.read_json(args.plan, "experiment-plan")
    instance_file = project_file(plan["instance"])
    original, source = protocol.read_json(instance_file)
    model.validate_instance(original)
    scripts = _check_plan(plan, original, source, args.allow_scripts)
    root = output_directory(args.run_id)
    plan_file = write_json(root / "experiment_plan.json", plan)
    plan_ref = ref(plan_file)
    plan_md = write(root / "experiment_plan.md", _render_plan(plan))
    trial_root = root / "trials"
    trial_root.mkdir()
    scenarios, rows, results, unresolved = [], [], [], []
    for scenario in plan["scenarios"]:
        for rep in range(1, plan["repetitions"] + 1):
            seed = plan["base_seed"] + rep - 1
            scenario_id = scenario["id"]
            case_root = trial_root / scenario_id / str(rep)
            case_root.mkdir(parents=True)
            changed, changes, invalid = modify(original, scenario, seed)
            raw_path = write_json(case_root / "instance.json", changed)
            raw_ref = ref(raw_path)
            model_file = case_root / "model.json"
            if not invalid:
                write_json(model_file, trial_model(args.run_id, changed, raw_ref, source, plan["approval"]))
            scenarios.append({"scenario_id": scenario_id, "seed": seed, "repetition": rep,
                              "instance": raw_ref, "changes": changes, "input_error": invalid})
            for method in plan["methods"]:
                out = case_root / method["id"]
                out.mkdir()
                value = _trial(out, method, seed, raw_path, model_file, plan["timeout_seconds"], invalid)
                value.update(scenario_id=scenario_id, method=method["id"], repetition=rep,
                             seed=seed, instance_sha256=raw_ref["sha256"])
                protocol.validate("experiment-trial", value)
                result_ref = ref(write_json(out / "trial.json", value))
                results.append(result_ref)
                rows.append({key: value[key] for key in FIELDS if key not in {"status", "result_path"}}
                            | {"status": value["outcome"], "result_path": result_ref["path"]})
                if value["outcome"] not in {"optimal", "feasible", "infeasible", "unbounded"}:
                    unresolved.append(f"{scenario_id}/{method['id']}/{rep}: {value['outcome']}")
    metrics = ref(write(root / "metrics.csv", csv_text(rows, FIELDS)))
    claims = _claim_rows(rows)
    compares = _compare(plan, rows, original["data"].get("sense") == "max")
    report = write(root / "experiment_report.md", _render_report(claims, compares))
    log = write(root / "experiment.log", "\n".join(
        f"{r['scenario_id']}/{r['method']}/{r['repetition']} {r['status']} "
        f"exit={r['returncode']} seconds={r['duration_seconds']:.6f} {r['result_path']}" for r in rows
    ) + "\n")
    code = [ref(ROOT / name) for name in ("tools/experiment.py", "tools/experiment_backend.py", "tools/solve.py",
                                         "tools/model.py", "tools/protocol.py", "requirements-lock.txt")]
    replay = write(root / "replay.py", _replay_source(plan_file, args.allow_scripts, [plan_ref, source, *code, *scripts]))
    manifest = protocol.envelope(args.run_id, plan["case_id"], "partial" if unresolved else "ok",
                                 [plan_source, source, *code, *scripts], unresolved)
    manifest.update(protocol="experiment/1.0", plan=plan_ref, metrics=metrics, scenarios=scenarios,
                    methods=plan["methods"], claims=claims, comparisons=compares, results=results,
                    outputs=[ref(p) for p in (plan_md, report, log, replay)], environment=_environment())
    protocol.validate("experiment-manifest", manifest)
    write_json(root / "experiment_manifest.json", manifest)
    print(root)
    return 0


def register(subparsers):
    parser = subparsers.add_parser("experiment", help="Run paired parameter or stress experiments")
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--allow-scripts", action="store_true")
    parser.set_defaults(handler=run)
    from sensitivity import register as register_sensitivity

    register_sensitivity(subparsers)
