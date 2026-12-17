"""SALib screen and variance-based indices for approved deterministic models."""
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
import warnings

import protocol
from experiment import ROOT, csv_text, finite, output_directory, project_file, ref, write, write_json

MORRIS_LEVELS = 4
CONFIDENCE = 0.95
BOOTSTRAP = 100


def check(plan, allow_scripts):
    if not allow_scripts:
        raise protocol.Invalid("Review the independent batch evaluator, then use --allow-scripts explicitly")
    if not plan["assumptions"].strip():
        raise protocol.Invalid("Record the basis for independence, bounds and determinism")
    names = [param["name"] for param in plan["parameters"]]
    if len(set(names)) != len(names) or "sample-id" in names or "response" in names:
        raise protocol.Invalid("Parameter names must be unique and may not use sample-id or response")
    for p in plan["parameters"]:
        if not (finite(p["lower"]) and finite(p["upper"]) and p["lower"] < p["upper"]
                and finite(p["upper"] - p["lower"])):
            raise protocol.Invalid("Sensitivity needs real finite strict bounds")
    n = plan["sample_size"]
    if plan["method"] == "sobol" and n & (n - 1):
        raise protocol.Invalid("Sobol base size must be a power of two")
    return project_file(plan["script"], script=True)


def _sample(plan):
    from SALib.sample import morris, sobol

    parameters = plan["parameters"]
    problem = {"num_vars": len(parameters), "names": [p["name"] for p in parameters],
               "bounds": [[p["lower"], p["upper"]] for p in parameters]}
    n, seed = plan["sample_size"], plan["seed"]
    if plan["method"] == "morris":
        bounds = morris.sample(problem, n, num_levels=MORRIS_LEVELS, seed=seed)
    else:
        bounds = sobol.sample(problem, n, calc_second_order=False, scramble=True, seed=seed)
    return problem, bounds


def _extract_values(stdout, expected):
    data = json.loads(stdout, parse_constant=protocol._invalid_constant,
                      object_pairs_hook=protocol._unique_pairs)
    values = data.get("values") if isinstance(data, dict) else None
    if not isinstance(values, list) or len(values) != expected or not all(finite(item) for item in values):
        raise protocol.Invalid("Evaluator must return one finite scalar for each design row in order")
    if min(values) == max(values):
        raise protocol.Invalid("Constant response does not yield interpretable sensitivity indices")
    return values


def _analyze(plan, problem, samples, values):
    import numpy as np
    from SALib.analyze import morris, sobol

    values = np.asarray(values, dtype=float)
    config = dict(num_resamples=BOOTSTRAP, conf_level=CONFIDENCE, seed=np.random.default_rng(plan["seed"]))
    if plan["method"] == "morris":
        values = morris.analyze(problem, samples, values, num_levels=MORRIS_LEVELS, **config)
        keys = ("mu", "mu_star", "sigma", "mu_star_conf")
    else:
        # The analyzer accepts an integer seed. Use a fixed positive replacement for seed zero.
        config["seed"] = plan["seed"] or 1
        values = sobol.analyze(problem, values, calc_second_order=False, **config)
        keys = ("S1", "S1_conf", "ST", "ST_conf")
    rows = []
    for i, name in enumerate(problem["names"]):
        record = {"parameter": name, **{k: float(values[k][i]) for k in keys}}
        if any(not finite(value) for key, value in record.items() if key != "parameter"):
            raise protocol.Invalid(f"Nonfinite sensitivity statistics for {name}")
        rows.append(record)
    return rows, ["parameter", *keys]


def run(args):
    plan, origin = protocol.read_json(args.plan, "experiment-sensitivity")
    script = check(plan, args.allow_scripts)
    root = output_directory(args.run_id)
    archived = ref(write_json(root / "sensitivity_plan.json", plan))
    design = response = indices = None
    library = None
    stderr = stdout = ""
    shape = None
    notices = []
    indices_data = []
    failure = None
    try:
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            problem, samples = _sample(plan)
            library = version("SALib")
            shape = [int(num) for num in samples.shape]
            sample_file = write_json(
                root / "samples.json",
                {"parameters": problem["names"], "samples": samples.tolist()},
            )
            design = ref(sample_file)
            command = [sys.executable, "-B", str(script), "--samples", str(sample_file), "--seed", str(plan["seed"])]
            result = subprocess.run(command, cwd=root, capture_output=True, encoding="utf-8",
                                    errors="replace", timeout=plan["timeout_seconds"], check=False)
            stdout, stderr = result.stdout, result.stderr
            if result.returncode:
                raise protocol.Invalid(f"Evaluator returned nonzero exit code {result.returncode}")
            values = _extract_values(stdout, shape[0])
            response = ref(write_json(root / "responses.json", {"values": values}))
            indices_data, fields = _analyze(plan, problem, samples, values)
            indices = ref(write(root / "sensitivity_indices.csv", csv_text(indices_data, fields)))
            notices = [str(warning.message) for warning in captured]
    except subprocess.TimeoutExpired as error:
        failure = "timeout"
        notices.append(f"Evaluator exceeded {plan['timeout_seconds']} seconds")
        stdout = (error.stdout or b"").decode("utf-8", "replace")
        stderr = (error.stderr or b"").decode("utf-8", "replace")
    except (ImportError, OSError) as error:
        failure = "tool_unavailable"
        notices.append(str(error))
    except (ValueError, OverflowError, RuntimeError) as error:
        failure = "invalid_or_failed_analysis"
        notices.append(str(error))
    log = ref(write(root / "sensitivity.log", "\n".join([
        f"method={plan['method']} seed={plan['seed']} outcome={failure or 'completed'}",
        *notices, stderr, "Raw evaluator output below.", stdout,
    ]) + "\n"))
    report = ref(write(root / "sensitivity_report.md", "\n".join([
        f"# {plan['method']} 敏感性分析", "", f"依据为 {plan['assumptions']}。", "",
        f"状态为 {failure or 'completed'}。实际设计行数为 {shape[0] if shape else 0}。",
        "分析针对本计划的独立均匀输入和确定性输出。小样本指标需结合区间及增加样本的稳定性核对。",
        "失败或缺失响应时保留设计与诊断，本次不给出敏感性指标。",
    ]) + "\n"))
    dependencies = [origin, ref(script), ref(ROOT / "tools/sensitivity.py"),
                    ref(ROOT / "tools/experiment.py"), ref(ROOT / "requirements-lock.txt")]
    snapshot = protocol.envelope(args.run_id, plan["case_id"], "partial" if failure else "ok", dependencies, notices)
    snapshot.update(protocol="sensitivity/1.0", plan=archived, method=plan["method"], seed=plan["seed"],
                    assumptions={"independent": True, "distribution": "uniform", "deterministic": True,
                                 "rationale": plan["assumptions"]},
                    design=design, response=response, indices=indices, design_shape=shape, method_config={
                        "sample_size": plan["sample_size"], "morris_levels": MORRIS_LEVELS if plan["method"] == "morris" else None,
                        "sample_seed": plan["seed"], "analysis_seed": plan["seed"] if plan["method"] == "morris" else plan["seed"] or 1,
                        "calc_second_order": False if plan["method"] == "sobol" else None,
                        "bootstrap_resamples": BOOTSTRAP, "confidence": CONFIDENCE,
                    }, salib_version=library, failure=failure, outputs=[log, report])
    write_json(root / "sensitivity_manifest.json", snapshot)
    print(root)
    return 0


def register(subparsers):
    parser = subparsers.add_parser("sensitivity", help="Run explicit independent-input Morris or Sobol analysis")
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--allow-scripts", action="store_true")
    parser.set_defaults(handler=run)
