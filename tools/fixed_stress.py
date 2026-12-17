"""Evaluate one recorded candidate against perturbed constraints without solving."""
from pathlib import Path

import experiment
import model
import protocol
import review


def evaluate(instance, solution):
    audit = review.Audit()
    reviewers = {"facility-location": review._review_facility,
                 "min-cost-flow": review._review_flow,
                 "linear-program": review._review_lp}
    reviewers[instance["kind"]](audit, instance["data"], {"solution": solution, "outcome": "feasible"})
    if audit.failed():
        audit.objective = None
    return audit


def run(args):
    plan, plan_ref = protocol.read_json(args.plan, "experiment-plan")
    base, base_ref = protocol.read_json(experiment.project_file(plan["instance"]), "instance")
    model.validate_instance(base)
    approved, model_ref = protocol.read_json(args.model, "model")
    solved, solve_ref = protocol.read_json(args.result, "solve")
    if (approved["case_id"] != base["case_id"] or solved["case_id"] != base["case_id"]
            or solved["kind"] != base["kind"] or approved["instance"] != base
            or solved["inputs"] != [model_ref] or solved["solution"] is None
            or solved["outcome"] not in experiment.HAS_CANDIDATE):
        raise protocol.Invalid("Fixed stress requires a candidate bound to this base model and instance")
    experiment._check_plan(plan, base, base_ref, False)
    candidate = solved["solution"]
    nominal = evaluate(base, candidate)
    if nominal.failed() or not review._close(nominal.objective, solved["objective"]):
        raise protocol.Invalid("The supplied nominal solution does not pass independent feasibility and cost checks")
    out = experiment.output_directory(args.run_id)
    cases = []
    for scenario in plan["scenarios"]:
        for rep in range(1, plan["repetitions"] + 1):
            scenario_seed = plan["base_seed"] + rep - 1
            changed, changes, failure = experiment.modify(base, scenario, scenario_seed)
            audit = evaluate(changed, candidate) if not failure else None
            outcome = "input_error" if failure else "fixed_infeasible" if audit.failed() else "fixed_feasible"
            cases.append({"scenario_id": scenario["id"], "repetition": rep, "scenario_seed": scenario_seed,
                          "solver_seed": None, "status": outcome,
                          "objective": audit.objective if audit else None,
                          "violations": audit.issues if audit else [], "input_error": failure, "changes": changes,
                          "checks": audit.checks if audit else {}})
    record = protocol.envelope(args.run_id, base["case_id"],
                               "partial" if any(c["input_error"] for c in cases) else "ok",
                               [plan_ref, base_ref, model_ref, solve_ref, experiment.ref(Path(__file__))])
    record.update(evaluation_mode="fixed_solution", reoptimized=False, nominal_objective=nominal.objective,
                  nominal_solver_seed=solved["settings"].get("seed"), records=cases)
    experiment.write_json(out/"fixed_stress.json", record)
    fields = ("scenario_id", "repetition", "scenario_seed", "solver_seed", "status", "objective")
    experiment.write(out/"metrics.csv", experiment.csv_text([{k:c[k] for k in fields} for c in cases], fields))
    print(out)
    return 0


def register(subparsers):
    parser = subparsers.add_parser("fixed-stress", help="Check the original decision under perturbed inputs")
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.set_defaults(handler=run)
