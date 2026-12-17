"""Solve general linear MILP inputs and verify small integer examples independently."""
import argparse
from fractions import Fraction
from importlib.metadata import PackageNotFoundError, version
from itertools import product
import math
from pathlib import Path
from time import perf_counter

from protocol import Invalid, ROOT, envelope, read_json, require_unique, validate, write_run

ENUMERATION_LIMIT = 100_000


def load_instance(path):
    model, origin = read_json(path, "milp-instance")
    data = model["data"]
    variables = data["variables"]
    require_unique(variables, "MILP variable")
    require_unique(data["constraints"], "MILP constraint")
    if len(data["objective"]) != len(variables) or any(
        len(row["coefficients"]) != len(variables) for row in data["constraints"]
    ):
        raise Invalid("MILP coefficient vectors must follow the declared variable order")
    if any(v["lower"] is not None and v["upper"] is not None and v["lower"] > v["upper"]
           for v in variables):
        raise Invalid("MILP variable bounds are reversed")
    return model, origin


def _approval(args):
    if args.dev_fixture:
        if args.approved_by or args.approval_note or not args.instance.resolve().is_relative_to(
            (ROOT / "evals/dev").resolve()
        ):
            raise Invalid("Development authorization is limited to an evals/dev fixture without human approval flags")
        return {"status": "development_fixture"}
    if not (args.approved_by or "").strip() or not (args.approval_note or "").strip():
        raise Invalid("MILP solving requires recorded model approval or a development fixture")
    return {"status": "approved", "by": args.approved_by.strip(), "note": args.approval_note.strip()}


def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _solve(data, time_limit):
    from scipy.optimize import Bounds, LinearConstraint, milp

    factor = 1 if data["sense"] == "min" else -1
    variables = data["variables"]
    bounds = Bounds(
        [v["lower"] if v["lower"] is not None else -math.inf for v in variables],
        [v["upper"] if v["upper"] is not None else math.inf for v in variables],
    )
    rows = data["constraints"]
    constraints = LinearConstraint(
        [r["coefficients"] for r in rows],
        [r["rhs"] if r["sense"] in {"ge", "eq"} else -math.inf for r in rows],
        [r["rhs"] if r["sense"] in {"le", "eq"} else math.inf for r in rows],
    ) if rows else None
    options = {"mip_rel_gap": 0.0}
    if time_limit is not None:
        options["time_limit"] = time_limit
    raw = milp([factor * c for c in data["objective"]],
               integrality=[int(v["integer"]) for v in variables], bounds=bounds,
               constraints=constraints, options=options)
    message = str(raw.message)
    has_solution = (
        raw.x is not None and raw.fun is not None
        and math.isfinite(float(raw.fun)) and all(math.isfinite(float(x)) for x in raw.x)
    )
    outcomes = {0: ("optimal", "completed"), 2: ("infeasible", "completed"),
                3: ("unbounded", "completed"), 4: ("solver_error", "unclassified_backend_status")}
    outcome, termination = outcomes.get(raw.status, ("unknown", "unconfirmed_stop_reason"))
    if raw.status == 0 and not has_solution:
        outcome, termination = "solver_error", "missing_incumbent"
    elif raw.status == 1:
        termination = "time_limit" if "time limit" in message.lower() else "iteration_or_other_limit"
        outcome = "feasible" if has_solution else "timeout" if termination == "time_limit" else "unknown"
    elif raw.status == 4 and "unbounded or infeasible" in message.lower():
        outcome, termination = "unknown", "infeasible_or_unbounded"
    fields = {"outcome": outcome, "termination": termination, "native_status": str(raw.status)}
    if outcome in {"optimal", "feasible"}:
        fields["solution"] = {"values": {v["id"]: float(x) for v, x in zip(variables, raw.x, strict=True)}}
        fields["objective"] = factor * float(raw.fun)
        bound = getattr(raw, "mip_dual_bound", None)
        if bound is not None and math.isfinite(float(bound)):
            fields["best_bound"] = factor * float(bound)
            fields["relative_gap"] = abs(fields["objective"] - fields["best_bound"]) / max(1, abs(fields["objective"]))
    return fields, message


def solve_run(args):
    start = perf_counter()
    inputs = []
    case_id = "invalid-milp"
    settings = {"time_limit_seconds": args.time_limit, "mip_rel_gap": 0.0}
    fields = {"kind": "mixed-integer-linear", "engine": "SciPy HiGHS MILP", "engine_version": None,
              "native_status": None, "solution": None, "objective": None, "best_bound": None,
              "relative_gap": None, "certificate": None}
    try:
        model, origin = load_instance(args.instance)
        inputs.append(origin)
        case_id = model["case_id"]
        settings["approval"] = _approval(args)
        if args.time_limit is not None and (not _finite(args.time_limit) or args.time_limit <= 0):
            settings["time_limit_seconds"] = None
            raise Invalid("MILP time limit must be finite and positive")
    except (OSError, ValueError) as error:
        fields.update(outcome="input_error", termination="input_validation_failed")
        if not _finite(settings["time_limit_seconds"]):
            settings["time_limit_seconds"] = None
        message = str(error)
    else:
        try:
            fields["engine_version"] = version("scipy")
            result, message = _solve(model["data"], args.time_limit)
            fields.update(result)
        except (ImportError, PackageNotFoundError) as error:
            fields.update(outcome="tool_unavailable", termination="backend_import_failed")
            message = str(error)
        except (OSError, ValueError, RuntimeError, OverflowError) as error:
            fields.update(outcome="solver_error", termination="backend_error")
            message = str(error)
    outcome = fields["outcome"]
    state = "ok" if outcome in {"optimal", "infeasible", "unbounded"} else (
        "blocked" if outcome == "tool_unavailable" else "error" if outcome in {"input_error", "solver_error"} else "partial"
    )
    record = envelope(args.run_id, case_id, state, inputs, [message] if state != "ok" else [])
    record.update(fields, duration_seconds=perf_counter() - start, settings=settings)
    validate("solve", record)
    print(write_run(args.run_id, {"solve_result.json": record, "solver-log.txt": message}))
    return 2 if state in {"blocked", "error"} else 0


def _enum(data):
    domains = []
    count = 1
    for v in data["variables"]:
        if not v["integer"] or v["lower"] is None or v["upper"] is None:
            return {"method": "bounded_integer_enumeration", "complete": False}
        values = range(math.ceil(v["lower"]), math.floor(v["upper"]) + 1)
        count *= len(values)
        if count > ENUMERATION_LIMIT:
            return {"method": "bounded_integer_enumeration", "complete": False, "limit": ENUMERATION_LIMIT}
        domains.append(values)
    vec = [Fraction(str(value)) for value in data["objective"]]
    rows = [
        ([Fraction(str(value)) for value in r["coefficients"]], r["sense"], Fraction(str(r["rhs"])))
        for r in data["constraints"]
    ]
    best = None
    feasible_count = 0
    for candidate in product(*domains):
        def dot(coefficients):
            return sum(c * x for c, x in zip(coefficients, candidate, strict=True))
        if any(not _constraint(dot(coef), rhs, sense, 0) for coef, sense, rhs in rows):
            continue
        feasible_count += 1
        cost = dot(vec)
        if best is None or (cost < best if data["sense"] == "min" else cost > best):
            best = cost
    return {"method": "bounded_integer_enumeration", "complete": True, "examined": count,
            "feasible_count": feasible_count, "best": float(best) if best is not None else None}


def _constraint(lhs, rhs, sense, tolerance):
    if sense == "le":
        return lhs <= rhs + tolerance
    if sense == "ge":
        return lhs >= rhs - tolerance
    return abs(lhs - rhs) <= tolerance


def _tolerance(a, b):
    return 1e-7 + 32 * math.ulp(max(1.0, abs(a), abs(b)))


def _close(a, b):
    return _finite(a) and _finite(b) and abs(a-b) <= _tolerance(a, b)


def _candidate_checks(data, values, issue):
    variables = data["variables"]
    if set(values) != {v["id"] for v in variables} or any(not _finite(x) for x in values.values()):
        issue("major", "solution.values", "变量缺失或数值非有限。", "需提供按变量 ID 对应的完整有限解。")
        return None
    x = [values[v["id"]] for v in variables]
    for value, v in zip(x, variables, strict=True):
        a, b = v["lower"], v["upper"]
        if ((a is not None and value < a and not _close(value, a))
            or (b is not None and value > b and not _close(value, b))
            or (v["integer"] and not _close(value, round(value)))):
            issue("critical", f"solution.values.{v['id']}", f"{value} 不符合变量界或整数域。", "复核变量界和整数域。")
    for row in data["constraints"]:
        lhs = math.fsum(c * v for c, v in zip(row["coefficients"], x, strict=True))
        rhs = row["rhs"]
        if not _finite(lhs) or not _constraint(lhs, rhs, row["sense"], _tolerance(lhs, rhs)):
            issue("critical", row["id"], f"约束左侧重算 {lhs}，要求 {row['sense']} {rhs}。", "复核对应约束及候选解。")
    cost = math.fsum(c * v for c, v in zip(data["objective"], x, strict=True))
    if _finite(cost):
        return cost
    issue("major", "objective", "重算目标超出可表示范围。", "调整量纲并重新求解。")
    return None


def review_run(args):
    model, model_ref = load_instance(args.instance)
    result, result_ref = read_json(args.result, "solve")
    data = model["data"]
    issues = []

    def issue(severity, location, evidence, remedy):
        issues.append({"severity": severity, "location": location, "evidence": evidence, "recommendation": remedy})

    outcome = result["outcome"]
    cost = None
    checks = {}
    if (result["case_id"] != model["case_id"] or result["inputs"] != [model_ref]
            or result["kind"] != model["kind"]):
        issue("critical", "inputs", "结果案例、模型类型或实例哈希不匹配。", "提供与结果对应的精确实例。")
    else:
        solution = result["solution"]
        if solution is not None and outcome not in {"optimal", "feasible", "timeout"}:
            issue("critical", "solution", f"{outcome} 与附带的解冲突。", "复核原生求解状态。")
        if solution is not None:
            try:
                cost = _candidate_checks(data, solution.get("values", {}), issue)
            except (ValueError, OverflowError) as error:
                issue("major", "solution", str(error), "复核数值尺度。")
            if cost is not None and not _close(result["objective"], cost):
                issue("critical", "objective", f"目标重算为 {cost}，声明为 {result['objective']}。", "复核成本。")
        elif outcome in {"optimal", "feasible"}:
            issue("critical", "solution", "有解的声明缺少候选。", "提供完整的候选向量。")
        if outcome in {"optimal", "infeasible", "unbounded"}:
            certificate = _enum(data)
            checks["optimality_or_infeasibility"] = certificate
            if not certificate["complete"]:
                issue("info", "outcome", "实例无法在全整数有限枚举范围内独立证明全局状态。", "提供独立界、反例、证书或可验算缩小例。")
            elif outcome == "optimal" and not _close(cost, certificate["best"]):
                issue("critical", "outcome", f"枚举最优值为 {certificate['best']}，候选重算为 {cost}。", "查找更优解或修正错误状态。")
            elif outcome == "infeasible" and certificate["feasible_count"]:
                issue("critical", "outcome", "完整枚举发现可行解。", "撤回不可行声明。")
            elif outcome == "unbounded":
                issue("critical", "outcome", "有限整数域不支持无界声明。", "核对状态和边界。")
        else:
            issue("info", "outcome", f"{outcome} 未提供独立全局结论。", "保留原生状态及其适用范围。")
    verdict = "fail" if any(item["severity"] in {"critical", "major"} for item in issues) else "partial" if issues else "pass"
    state = {"pass": "ok", "partial": "partial", "fail": "error"}[verdict]
    review = envelope(args.run_id, model["case_id"], state, [model_ref, result_ref], [i["evidence"] for i in issues])
    review.update(verdict=verdict, issues=issues, checks=checks, objective_recomputed=cost)
    validate("review", review)
    lines = ["# MILP 独立评审", "", f"评审结果为 {verdict}。", f"重算目标为 {cost}。"]
    lines.extend(f"- {i['severity']} · {i['location']}。{i['evidence']} {i['recommendation']}" for i in issues)
    print(write_run(args.run_id, {"review.json": review, "review.md": "\n".join(lines)}))
    return 2 if verdict == "fail" else 0


def register(subparsers):
    run = subparsers.add_parser("milp", help="Solve an approved general MILP instance")
    run.add_argument("--instance", required=True, type=Path)
    run.add_argument("--run-id", required=True)
    run.add_argument("--time-limit", type=float)
    run.add_argument("--dev-fixture", action="store_true")
    run.add_argument("--approved-by")
    run.add_argument("--approval-note")
    run.set_defaults(handler=solve_run)
    review = subparsers.add_parser("review-milp", help="Check a MILP candidate independently")
    review.add_argument("--instance", required=True, type=Path)
    review.add_argument("--result", required=True, type=Path)
    review.add_argument("--run-id", required=True)
    review.set_defaults(handler=review_run)
