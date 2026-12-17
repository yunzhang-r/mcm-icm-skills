"""Execute the supported optimization backends and preserve native evidence."""
from contextlib import nullcontext
from importlib.metadata import PackageNotFoundError, distribution, version
import math
import os
from pathlib import Path
from time import perf_counter

from model import validate_instance
from protocol import Invalid, envelope, read_json, validate, write_run

LP_TOLERANCE = 1e-7
ENGINES = {
    "facility-location": ("OR-Tools CP-SAT", "ortools"),
    "min-cost-flow": ("OR-Tools SimpleMinCostFlow", "ortools"),
    "linear-program": ("SciPy HiGHS", "scipy"),
}


def normalize(engine, native, message=""):
    if engine == "facility-location":
        return {
            "OPTIMAL": ("optimal", "completed"),
            "FEASIBLE": ("feasible", "search_stopped"),
            "INFEASIBLE": ("infeasible", "completed"),
            "MODEL_INVALID": ("input_error", "backend_rejected_model"),
        }.get(native, ("unknown", "unconfirmed_stop_reason"))
    if engine == "min-cost-flow":
        return {
            "OPTIMAL": ("optimal", "completed"),
            "FEASIBLE": ("feasible", "search_stopped"),
            "INFEASIBLE": ("infeasible", "completed"),
            "UNBALANCED": ("input_error", "backend_rejected_supply_balance"),
            "BAD_COST_RANGE": ("input_error", "backend_rejected_cost_range"),
            "BAD_CAPACITY_RANGE": ("input_error", "backend_rejected_capacity_range"),
            "BAD_RESULT": ("solver_error", "backend_returned_bad_result"),
        }.get(native, ("unknown", "unconfirmed_stop_reason"))
    if native == "1":
        return ("timeout", "time_limit") if "time limit" in message.lower() else ("unknown", "iteration_or_other_limit")
    return {
        "0": ("optimal", "completed"),
        "2": ("infeasible", "completed"),
        "3": ("unbounded", "completed"),
        "4": ("solver_error", "backend_numerical_issue"),
    }.get(native, ("unknown", "unconfirmed_stop_reason"))


def _facility(data, limit):
    if os.name == "nt":
        # The CP-SAT wheel depends on this loader. Detect blocked initialization
        # before importing an extension that can abort the Python process.
        import ctypes

        if not hasattr(ctypes, "WinDLL"):
            raise ImportError("CP-SAT requires the Windows ctypes loader")
    from ortools.sat.python import cp_model

    facilities = data["facilities"]
    customers = data["customers"]
    rates = data["unit_costs"]
    mod = cp_model.CpModel()
    opened = [mod.new_bool_var(f"open_{site['id']}") for site in facilities]
    assignment = [
        [mod.new_bool_var(f"assign_{site['id']}_{customer['id']}") for customer in customers]
        for site in facilities
    ]
    for j in range(len(customers)):
        mod.add_exactly_one(row[j] for row in assignment)
    for i, site in enumerate(facilities):
        mod.add(sum(x * customer["demand"] for x, customer in zip(assignment[i], customers, strict=True))
                <= site["capacity"] * opened[i])
        for x in assignment[i]:
            mod.add(x <= opened[i])
    mod.minimize(
        sum(variable * site["opening_cost"] for variable, site in zip(opened, facilities, strict=True))
        + sum(assignment[i][j] * customer["demand"] * rates[i][j]
              for i in range(len(facilities)) for j, customer in enumerate(customers))
    )
    solver = cp_model.CpSolver()
    solver.parameters.random_seed = 0
    solver.parameters.num_search_workers = 1
    solver.parameters.absolute_gap_limit = 0
    solver.parameters.relative_gap_limit = 0
    if limit is not None:
        solver.parameters.max_time_in_seconds = limit
    raw = solver.solve(mod)
    status = solver.status_name(raw)
    result = {"native_status": status, "log": solver.response_stats()}
    if raw in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        result.update(
            solution={
                "open": {site["id"]: solver.value(var) for site, var in zip(facilities, opened, strict=True)},
                "assignments": {
                    customer["id"]: next(site["id"] for site, row in zip(facilities, assignment, strict=True)
                                         if solver.value(row[j]))
                    for j, customer in enumerate(customers)
                },
            },
            objective=int(solver.objective_value),
            best_bound=int(solver.best_objective_bound),
        )
    return result


def _flow(data, _limit):
    from ortools.graph.python import min_cost_flow

    solver = min_cost_flow.SimpleMinCostFlow()
    index = {node["id"]: i for i, node in enumerate(data["nodes"])}
    arc_ids = {
        arc["id"]: solver.add_arc_with_capacity_and_unit_cost(
            index[arc["tail"]], index[arc["head"]], arc["capacity"], arc["unit_cost"]
        )
        for arc in data["arcs"]
    }
    for node in data["nodes"]:
        solver.set_node_supply(index[node["id"]], node["supply"])
    raw = solver.solve()
    result = {"native_status": raw.name, "log": f"SimpleMinCostFlow.solve() status={raw.name}"}
    if raw == solver.OPTIMAL:
        result.update(
            solution={"flows": {name: solver.flow(edge_id) for name, edge_id in arc_ids.items()}},
            objective=solver.optimal_cost(),
            best_bound=solver.optimal_cost(),
        )
    return result


def _lp(data, limit):
    from scipy.optimize import linprog

    factor = 1 if data["sense"] == "min" else -1
    inequalities = []
    equalities = []
    for row in data["constraints"]:
        if row["sense"] == "eq":
            equalities.append((row["id"], row["coefficients"], row["rhs"]))
        else:
            sign = 1 if row["sense"] == "le" else -1
            inequalities.append((row["id"], [sign * a for a in row["coefficients"]], sign * row["rhs"]))
    bounds = [(variable["lower"], variable["upper"]) for variable in data["variables"]]
    options = {"primal_feasibility_tolerance": LP_TOLERANCE, "dual_feasibility_tolerance": LP_TOLERANCE}
    if limit is not None:
        options["time_limit"] = limit
    raw = linprog(
        [factor * c for c in data["objective"]],
        A_ub=[row[1] for row in inequalities] or None, b_ub=[row[2] for row in inequalities] or None,
        A_eq=[row[1] for row in equalities] or None, b_eq=[row[2] for row in equalities] or None,
        bounds=bounds, method="highs", options=options,
    )
    result = {"native_status": str(raw.status), "log": raw.message}
    if raw.status == 0 and raw.x is not None:
        ids = [variable["id"] for variable in data["variables"]]
        result.update(
            objective=float(factor * raw.fun),
            best_bound=float(factor * raw.fun),
            solution={"values": dict(zip(ids, map(float, raw.x), strict=True))},
            certificate={
                "method": "highs-marginals-standard-min",
                "constraints": {
                    row[0]: float(multiplier)
                    for rows, marginals in ((inequalities, raw.ineqlin.marginals), (equalities, raw.eqlin.marginals))
                    for row, multiplier in zip(rows, marginals, strict=True)
                },
                "lower": dict(zip(ids, map(float, raw.lower.marginals), strict=True)),
                "upper": dict(zip(ids, map(float, raw.upper.marginals), strict=True)),
            },
        )
    return result


BACKENDS = {"facility-location": _facility, "min-cost-flow": _flow, "linear-program": _lp}


def _flow_wheel_directory():
    if os.name != "nt":
        return nullcontext()
    directory = Path(distribution("ortools").locate_file("ortools/.libs"))
    if directory.is_dir():
        try:
            return os.add_dll_directory(str(directory))
        except OSError as error:
            raise ImportError(f"Cannot load the installed OR-Tools wheel directory: {error}") from error
    return nullcontext()


def _state(outcome):
    if outcome in {"optimal", "infeasible", "unbounded"}:
        return "ok"
    if outcome == "tool_unavailable":
        return "blocked"
    if outcome in {"input_error", "solver_error"}:
        return "error"
    return "partial"


def run(args):
    start = perf_counter()
    kind = engine = engine_version = None
    case_id = "invalid-input"
    found = {}
    unresolved = []
    inputs = []
    settings = {}
    log = ""
    try:
        model, source = read_json(args.model)
        inputs.append(source)
        validate("model", model)
        case_id = model["case_id"]
        if model["approval"]["status"] == "pending" or model["state"] in {"blocked", "error"}:
            raise Invalid("Model is pending approval or blocked")
        approval = model["approval"]
        if approval["status"] == "approved" and not (approval["by"] or "").strip():
            raise Invalid("Human approval must name the approver")
        if approval["status"] == "development_fixture" and (
            not model["inputs"] or not model["inputs"][0]["path"].startswith("evals/dev/")
        ):
            raise Invalid("Development fixture approval requires a project development input")
        instance = model["instance"]
        if instance["case_id"] != case_id:
            raise Invalid("Model and instance case_id differ")
        validate_instance(instance)
        kind = instance["kind"]
        engine, package = ENGINES[kind]
        limit = args.time_limit
        if limit is not None and (not math.isfinite(limit) or limit <= 0):
            raise Invalid("Time limit must be finite and positive")
        if limit is not None and kind == "min-cost-flow":
            raise Invalid("SimpleMinCostFlow has no exposed wall-time limit")
        settings = {"time_limit_seconds": limit}
        if kind == "facility-location":
            settings.update(seed=0, workers=1, absolute_gap_limit=0, relative_gap_limit=0)
        elif kind == "linear-program":
            settings.update(primal_feasibility_tolerance=LP_TOLERANCE, dual_feasibility_tolerance=LP_TOLERANCE)
        engine_version = version(package)
        loader = _flow_wheel_directory() if kind == "min-cost-flow" else nullcontext()
        with loader:
            found = BACKENDS[kind](instance["data"], limit)
        log = found.pop("log")
        outcome, termination = normalize(kind, found["native_status"], log)
        if outcome == "optimal" and found.get("solution") is None:
            outcome, termination = "solver_error", "missing_incumbent"
        if outcome in {"optimal", "feasible"} and not math.isfinite(found.get("objective", math.nan)):
            raise RuntimeError("Backend produced a missing or nonfinite objective")
        if outcome in {"unknown", "timeout", "feasible", "input_error", "solver_error"}:
            unresolved.append(f"{outcome}: {termination}. Consult solver-log.txt.")
    except (PackageNotFoundError, ImportError) as error:
        outcome, termination, log = "tool_unavailable", "backend_import_failed", str(error)
        unresolved.append(log)
    except (OSError, ValueError) as error:
        outcome, termination, log = "input_error", "input_validation_failed", str(error)
        unresolved.append(log)
    except (RuntimeError, OverflowError, StopIteration) as error:
        outcome, termination, log = "solver_error", "backend_failed", str(error) or type(error).__name__
        unresolved.append(log)
    if outcome not in {"optimal", "feasible", "timeout", "local_optimum"}:
        found = {k: v for k, v in found.items() if k == "native_status"}
    result = envelope(args.run_id, case_id, _state(outcome), inputs, unresolved)
    result.update(
        kind=kind, outcome=outcome, engine=engine, engine_version=engine_version, termination=termination,
        native_status=None, duration_seconds=perf_counter() - start, settings=settings,
        solution=None, objective=None, best_bound=None, relative_gap=None, certificate=None,
    )
    result.update(found)
    if result["best_bound"] is not None and result["objective"] is not None:
        result["relative_gap"] = abs(result["objective"] - result["best_bound"]) / max(1, abs(result["objective"]))
    validate("solve", result)
    print(write_run(args.run_id, {"solve_result.json": result, "solver-log.txt": log}))
    return 2 if outcome in {"input_error", "solver_error", "tool_unavailable"} else 0


def register(subparsers):
    parser = subparsers.add_parser("solve", help="Solve an approved model and record native status")
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--time-limit", type=float)
    parser.add_argument("--run-id", required=True)
    parser.set_defaults(handler=run)
