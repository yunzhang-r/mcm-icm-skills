"""Validate and document one model family before its solve."""
from pathlib import Path

from protocol import Invalid, ROOT, envelope, read_json, require_unique, validate, write_run

EXACT_LIMIT = 2**50
LP_LIMIT = 1e12
FAMILIES = {
    "facility-location": (
        "B 型不可拆分设施选址",
        "用二元 y_i 表示设施启用，二元 x_ij 表示客户 j 完整分配给设施 i。",
        "min Σ_i f_i y_i + Σ_i Σ_j d_j c_ij x_ij",
        "Σ_i x_ij = 1（每客户）；Σ_j d_j x_ij ≤ C_i y_i（每设施）；x_ij ≤ y_i。",
        ("客户需求正整数且不可拆分，所有设施到客户的分配均可选。", "运输系数按需求单位计价，设施启用费非负。"),
    ),
    "min-cost-flow": (
        "D 型有向整数最小费用流",
        "每条有向弧 e 有独立整数流量 f_e，平行弧保留各自容量、费用与 ID。",
        "min Σ_e c_e f_e",
        "0 ≤ f_e ≤ u_e；Σ_{e 从 v 出} f_e − Σ_{e 入 v} f_e = b_v（每节点）。",
        ("正 b_v 表示供给，负 b_v 表示需求。弧容量有限，允许费用为负。",),
    ),
    "linear-program": (
        "连续线性规划",
        "每个 x_j 为实数，lower/upper 为独立方向的边界。null 代表该方向没有边界。",
        "按 sense 最小化或最大化 cᵀx",
        "对每个约束按 le、eq 或 ge 与其 rhs 比较；所有变量满足显式上下界。",
        ("目标、约束及变量边界均使用声明的线性系数与连续域。",),
    ),
}


def _check_facility(data):
    facilities = data["facilities"]
    customers = data["customers"]
    costs = data["unit_costs"]
    require_unique(facilities, "facility")
    require_unique(customers, "customer")
    if len(costs) != len(facilities) or any(len(row) != len(customers) for row in costs):
        raise Invalid("unit_costs must have facilities as rows and customers as columns")
    charge = sum(f["opening_cost"] for f in facilities) + sum(
        rate * customer["demand"] for row in costs for rate, customer in zip(row, customers, strict=True)
    )
    total_demand = sum(customer["demand"] for customer in customers)
    max_capacity = max(f["capacity"] for f in facilities)
    if max(charge, total_demand + max_capacity) > EXACT_LIMIT:
        raise Invalid("Facility coefficients exceed the project's safe integer limit")


def _check_flow(data):
    nodes = require_unique(data["nodes"], "node")
    require_unique(data["arcs"], "arc")
    if sum(row["supply"] for row in data["nodes"]) != 0:
        raise Invalid("Flow input requires total supply and demand to balance")
    for arc in data["arcs"]:
        if not {arc["tail"], arc["head"]} <= nodes or arc["tail"] == arc["head"]:
            raise Invalid(f"Arc {arc['id']} must use two distinct declared endpoints")
    capacity_sum = sum(arc["capacity"] for arc in data["arcs"])
    supply_sum = sum(abs(row["supply"]) for row in data["nodes"])
    max_arc_cost = max((abs(arc["unit_cost"]) for arc in data["arcs"]), default=0)
    if max(capacity_sum, supply_sum, max_arc_cost) > EXACT_LIMIT:
        raise Invalid("Flow capacities, supplies or fees exceed the project's safe integer limit")
    if sum(arc["capacity"] * abs(arc["unit_cost"]) for arc in data["arcs"]) > EXACT_LIMIT:
        raise Invalid("Flow objective exceeds the project's safe integer limit")


def _check_lp(data):
    variables = data["variables"]
    constraints = data["constraints"]
    require_unique(variables, "variable")
    require_unique(constraints, "linear constraint")
    size = len(variables)
    if len(data["objective"]) != size or any(len(row["coefficients"]) != size for row in constraints):
        raise Invalid("Each objective or constraint vector must align with variables")
    numbers = list(data["objective"])
    for row in variables:
        lower, upper = row["lower"], row["upper"]
        if lower is not None and upper is not None and lower > upper:
            raise Invalid(f"Reversed bounds for {row['id']}")
        numbers.extend(value for value in (lower, upper) if value is not None)
    for row in constraints:
        numbers.extend(row["coefficients"])
        numbers.append(row["rhs"])
    if any(not abs(value) <= LP_LIMIT for value in numbers):
        raise Invalid("LP data must be finite and within the project's coefficient limit")


VALIDATORS = {"facility-location": _check_facility, "min-cost-flow": _check_flow, "linear-program": _check_lp}


def validate_instance(instance):
    validate("instance", instance)
    VALIDATORS[instance["kind"]](instance["data"])


def _approval(args, req, missing):
    if args.dev_fixture and args.approved_by:
        raise Invalid("Choose human approval or a development fixture")
    if args.approval_note and not args.approved_by:
        raise Invalid("Approval note requires --approved-by")
    if args.approved_by and (not args.approved_by.strip() or not (args.approval_note or "").strip()):
        raise Invalid("Human approval requires a nonblank name and approval note")
    if args.dev_fixture and not args.instance.resolve().is_relative_to((ROOT / "evals/dev").resolve()):
        raise Invalid("--dev-fixture is limited to raw fixtures under evals/dev")
    if args.dev_fixture or args.approved_by:
        if missing or (req and req["state"] == "blocked"):
            raise Invalid("Resolve blocking requirements and unmapped hard constraints before approval")
        if args.dev_fixture:
            return {"status": "development_fixture", "by": None, "note": "仅用于项目合成开发测试。"}
        return {"status": "approved", "by": args.approved_by.strip(), "note": args.approval_note.strip()}
    return {"status": "pending", "by": None, "note": "待团队确认模型及关键假设。"}


def _render(record):
    title, variables, objective, constraints, _ = FAMILIES[record["instance"]["kind"]]
    lines = [
        f"# 数学模型 · {record['case_id']}", "", title, "",
        "## 变量、目标与约束", "", variables, "", objective, "", constraints,
        "", "## 假设与需求映射", "",
    ]
    lines.extend(f"- {item['id']} · {item['statement']}" for item in record["assumptions"])
    if record["links"]:
        lines.extend(f"- {item['model_item']} 对应 {', '.join(item['requirement_ids'])}" for item in record["links"])
    else:
        lines.append("- 本次输入为独立实例，未提供题面需求映射。")
    approval = record["approval"]
    lines.extend(["", "## 批准及未决事项", "", f"- {approval['status']} · {approval['note']}"])
    if approval["by"]:
        lines.append(f"- 批准人：{approval['by']}")
    lines.extend(f"- {item}" for item in record["unresolved"])
    return "\n".join(lines)


def run(args):
    instance, origin = read_json(args.instance)
    validate_instance(instance)
    inputs = [origin]
    req = None
    if args.requirements:
        req, source = read_json(args.requirements, "requirements")
        inputs.append(source)
        if req["case_id"] != instance["case_id"]:
            raise Invalid("Requirements and model case_id differ")
    assumptions = [
        {"id": f"A-{index}", "statement": statement}
        for index, statement in enumerate(FAMILIES[instance["kind"]][-1], start=1)
    ]
    links = []
    if args.draft:
        draft, source = read_json(args.draft, "model-input")
        inputs.append(source)
        assumptions += draft["assumptions"]
        links = draft["links"]
    require_unique(assumptions, "assumption")
    known = {item["id"] for key in ("subtasks", "constraints", "data_needs") for item in req[key]} if req else set()
    hard = {item["id"] for item in req["constraints"]} if req else set()
    linked = {rid for link in links for rid in link["requirement_ids"]}
    if linked - known:
        raise Invalid(f"Unknown requirement IDs: {', '.join(sorted(linked - known))}")
    missing = sorted(hard - linked)
    approval = _approval(args, req, missing)
    unresolved = list(req["unresolved"]) if req else []
    unresolved.extend("缺少约束映射 " + rid for rid in missing)
    if approval["status"] == "pending":
        unresolved.append("模型和关键假设待人工确认。")
    state = "blocked" if missing or (req and req["state"] == "blocked") else "partial" if unresolved else "ok"
    record = envelope(args.run_id, instance["case_id"], state, inputs, unresolved)
    record.update(instance=instance, approval=approval, assumptions=assumptions, links=links)
    validate("model", record)
    print(write_run(args.run_id, {"model.json": record, "model_spec.md": _render(record)}))
    return 0


def register(subparsers):
    parser = subparsers.add_parser("model", help="Make a scoped mathematical model artifact")
    parser.add_argument("--instance", required=True, type=Path)
    parser.add_argument("--requirements", type=Path)
    parser.add_argument("--draft", type=Path)
    parser.add_argument("--approved-by")
    parser.add_argument("--approval-note")
    parser.add_argument("--dev-fixture", action="store_true")
    parser.add_argument("--run-id", required=True)
    parser.set_defaults(handler=run)
