"""Independently audit solver artifacts without importing the solver module."""
from itertools import product
import math
from pathlib import Path

from model import validate_instance
from protocol import Invalid, envelope, read_json, validate, write_run

ENUM_LIMIT = 100_000
ABS_TOLERANCE = 1e-7


class Audit:
    def __init__(self):
        self.checks = {}
        self.issues = []
        self.objective = None

    def issue(self, location, evidence, recommendation, severity="major"):
        self.issues.append({
            "severity": severity, "location": location,
            "evidence": evidence, "recommendation": recommendation,
        })

    def uncertain(self, location, evidence, recommendation):
        self.issue(location, evidence, recommendation, "info")

    def failed(self):
        return any(item["severity"] in {"critical", "major"} for item in self.issues)


def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _tol(lhs, rhs):
    return ABS_TOLERANCE + 32 * math.ulp(max(1.0, abs(lhs), abs(rhs)))


def _close(lhs, rhs):
    return _finite(lhs) and _finite(rhs) and abs(lhs - rhs) <= _tol(lhs, rhs)


def _facility_cost(audit, data, candidate):
    sites = {record["id"]: record for record in data["facilities"]}
    customers = {record["id"]: record for record in data["customers"]}
    openings = candidate.get("open", {})
    assignments = candidate.get("assignments", {})
    if set(openings) != sites.keys() or set(assignments) != customers.keys():
        audit.issue("solution", "开点或分配的 ID 集合与实例不同。", "提交每个设施和客户的完整结果。")
        return
    loads = dict.fromkeys(sites, 0)
    for customer, assignment in assignments.items():
        if assignment not in sites or openings[assignment] != 1:
            audit.issue(f"solution.assignments.{customer}", f"分配至无效或关闭的设施 {assignment}。", "修正分配与启用联动。")
        else:
            loads[assignment] += customers[customer]["demand"]
    for site, opened in openings.items():
        if opened not in (0, 1):
            audit.issue(f"solution.open.{site}", f"启用值 {opened} 超出二元域。", "提交 0 或 1 的启用值。")
        limit = sites[site]["capacity"] * opened
        if loads[site] > limit:
            audit.issue(f"facility.{site}.capacity", f"实际负载 {loads[site]} 超出可用容量 {limit}。", "重新分配客户或核查容量。")
    audit.checks["loads"] = loads
    if not audit.failed():
        opening_cost = sum(site["opening_cost"] * openings[site["id"]] for site in sites.values())
        site_index = {site: i for i, site in enumerate(sites)}
        shipping_cost = sum(
            customers[customer]["demand"] * data["unit_costs"][site_index[assignments[customer]]][j]
            for j, customer in enumerate(customers)
        )
        audit.checks["cost_breakdown"] = {"opening": opening_cost, "shipping": shipping_cost}
        audit.objective = opening_cost + shipping_cost


def _enumerate_facility(data):
    sites, customers = data["facilities"], data["customers"]
    demands = [customer["demand"] for customer in customers]
    capacities = [site["capacity"] for site in sites]
    assignments = 1
    for _ in customers:
        assignments *= len(sites)
        if assignments > ENUM_LIMIT:
            break
    if sum(demands) > sum(capacities) or max(demands) > max(capacities):
        return {"method": "capacity_necessary_condition", "complete": True, "best": None, "optimum_count": 0}
    if assignments > ENUM_LIMIT:
        return {"method": "enumeration", "complete": False, "assignment_limit": ENUM_LIMIT}
    rates = data["unit_costs"]
    free_sites = {i for i, site in enumerate(sites) if site["opening_cost"] == 0}
    best = None
    count = 0
    for selection in product(range(len(sites)), repeat=len(customers)):
        loads = [0] * len(sites)
        for i, demand in zip(selection, demands, strict=True):
            loads[i] += demand
        if any(load > capacity for load, capacity in zip(loads, capacities, strict=True)):
            continue
        used = set(selection)
        objective = sum(sites[i]["opening_cost"] for i in used)
        objective += sum(rates[i][j] * demand for j, (i, demand) in enumerate(zip(selection, demands, strict=True)))
        equivalent_openings = 2 ** len(free_sites - used)
        if best is None or objective < best:
            best, count = objective, equivalent_openings
        elif objective == best:
            count += equivalent_openings
    return {"method": "enumeration", "complete": True, "assignments_examined": assignments, "best": best, "optimum_count": count}


def _review_facility(audit, data, result):
    if result["solution"] is not None:
        _facility_cost(audit, data, result["solution"])
    if result["outcome"] not in {"optimal", "infeasible"}:
        return
    proof = _enumerate_facility(data)
    audit.checks["optimality_or_infeasibility"] = proof
    if not proof["complete"]:
        audit.uncertain("outcome", "独立枚举超过限制。", "提供独立可证界或缩小测试实例。")
    elif result["outcome"] == "infeasible" and proof["best"] is not None:
        audit.issue("outcome", f"枚举得到可行解及最优值 {proof['best']}。", "修正错误的不可行声明。", "critical")
    elif result["outcome"] == "optimal" and audit.objective is not None and proof["best"] != audit.objective:
        audit.issue("outcome", f"独立枚举最优值 {proof['best']}，候选重算值 {audit.objective}。", "复查费用与最优性判定。", "critical")


def _review_flow(audit, data, result):
    import networkx as nx

    if result["outcome"] == "infeasible":
        graph = nx.DiGraph()
        start, end = object(), object()
        graph.add_nodes_from([start, end])
        total = 0
        for node in data["nodes"]:
            identifier, supply = node["id"], node["supply"]
            graph.add_node(identifier)
            if supply > 0:
                graph.add_edge(start, identifier, capacity=supply)
                total += supply
            elif supply < 0:
                graph.add_edge(identifier, end, capacity=-supply)
        for arc in data["arcs"]:
            u, v = arc["tail"], arc["head"]
            cap = graph.get_edge_data(u, v, {}).get("capacity", 0)
            graph.add_edge(u, v, capacity=cap + arc["capacity"])
        cut_value, (side, _) = nx.minimum_cut(graph, start, end)
        audit.checks["optimality_or_infeasibility"] = {
            "method": "supply_cut", "capacity": cut_value,
            "required_supply": total, "source_side": sorted(node for node in side if isinstance(node, str)),
        }
        if cut_value >= total:
            audit.issue("outcome", f"独立容量割允许 {cut_value} 单位，目标供给 {total}。", "复查求解器与流模型，撤回不可行声明。", "critical")
        return
    if result["solution"] is None:
        return
    arcs = data["arcs"]
    flows = result["solution"].get("flows", {})
    if flows.keys() != {arc["id"] for arc in arcs}:
        audit.issue("solution.flows", "弧 ID 集合与实例不一致。", "为所有弧提供流量，包括零流弧。")
        return
    balance = dict.fromkeys((node["id"] for node in data["nodes"]), 0)
    residual = nx.MultiDiGraph()
    for arc in arcs:
        flow = flows[arc["id"]]
        u, v, capacity, cost = arc["tail"], arc["head"], arc["capacity"], arc["unit_cost"]
        if not 0 <= flow <= capacity:
            audit.issue(f"solution.flows.{arc['id']}", f"流量 {flow} 超出区间 [0,{capacity}]。", "修正流量或弧容量。")
        balance[u] += flow
        balance[v] -= flow
        if flow < capacity:
            residual.add_edge(u, v, weight=cost)
        if flow > 0:
            residual.add_edge(v, u, weight=-cost)
    for node in data["nodes"]:
        name = node["id"]
        if balance[name] != node["supply"]:
            audit.issue(f"node.{name}.balance", f"出流减入流为 {balance[name]}，要求 {node['supply']}。", "恢复节点守恒并复核方向。")
    audit.checks["net_outflow"] = balance
    audit.objective = sum(flows[a["id"]] * a["unit_cost"] for a in arcs)
    if not audit.failed() and result["outcome"] == "optimal":
        negative = nx.negative_edge_cycle(residual, weight="weight")
        audit.checks["optimality_or_infeasibility"] = {"method": "residual_negative_cycle", "negative_cycle": negative}
        if negative:
            audit.issue("outcome", "残量网络存在负费用回路，可沿回路增广降低费用。", "保留可行解并重新优化。", "critical")


def _lp_dual(audit, data, certificate, objective):
    if not isinstance(certificate, dict) or certificate.get("method") != "highs-marginals-standard-min":
        audit.uncertain("certificate", "缺少可独立验证的 LP 对偶乘子。", "保留最优性待核，补充对偶证据。")
        return
    variables, constraints = data["variables"], data["constraints"]
    ids = {item["id"] for item in variables}
    y, l, u = [certificate.get(key) for key in ("constraints", "lower", "upper")]
    if any(not isinstance(table, dict) or table.keys() != wanted or any(not _finite(v) for v in table.values())
           for table, wanted in ((y, {row["id"] for row in constraints}), (l, ids), (u, ids))):
        audit.issue("certificate", "乘子 ID 或数值缺失、超出范围。", "使用与实例匹配的完整有限乘子。")
        return
    factor = 1 if data["sense"] == "min" else -1
    sign_ok = True
    normalized = [(row, -1 if row["sense"] == "ge" else 1) for row in constraints]
    for row, _ in normalized:
        if row["sense"] != "eq" and y[row["id"]] > _tol(y[row["id"]], 0):
            sign_ok = False
    values = [sign * row["rhs"] * y[row["id"]] for row, sign in normalized]
    stationarity = True
    for j, variable in enumerate(variables):
        name = variable["id"]
        lower, upper = variable["lower"], variable["upper"]
        lower_price, upper_price = l[name], u[name]
        if lower_price < -_tol(lower_price, 0) or upper_price > _tol(upper_price, 0):
            sign_ok = False
        if (lower is None and not _close(lower_price, 0)) or (upper is None and not _close(upper_price, 0)):
            sign_ok = False
        if lower is not None:
            values.append(lower * lower_price)
        if upper is not None:
            values.append(upper * upper_price)
        actual = math.fsum([sign * row["coefficients"][j] * y[row["id"]] for row, sign in normalized]
                           + [lower_price, upper_price])
        stationarity = stationarity and _close(actual, factor * data["objective"][j])
    dual = math.fsum(values)
    gap_ok = _close(dual, factor * objective)
    audit.checks["optimality_or_infeasibility"] = {
        "method": "independent_lp_dual_check", "signs_ok": sign_ok,
        "stationarity_ok": stationarity, "dual_primal_match": gap_ok, "dual_bound": factor * dual,
    }
    if not (sign_ok and stationarity and gap_ok):
        audit.issue("certificate", f"对偶符号 {sign_ok}，驻点条件 {stationarity}，原始与对偶值一致 {gap_ok}。", "重算正确的对偶乘子并核对目标方向。", "critical")


def _review_lp(audit, data, result):
    if result["outcome"] in {"infeasible", "unbounded"}:
        audit.uncertain("outcome", "当前只有 LP 后端状态，缺独立不可行证书或可行基点与下降方向。", "补 Farkas 证据或核查无界射线。")
    if result["solution"] is None:
        return
    values = result["solution"].get("values", {})
    if values.keys() != {variable["id"] for variable in data["variables"]} or any(not _finite(x) for x in values.values()):
        audit.issue("solution.values", "变量缺失、不匹配或非有限。", "提交完整有限变量值。")
        return
    for variable in data["variables"]:
        identifier = variable["id"]
        value, lower, upper = values[identifier], variable["lower"], variable["upper"]
        if (lower is not None and value < lower and not _close(value, lower)) or (
            upper is not None and value > upper and not _close(value, upper)
        ):
            audit.issue(f"variable.{identifier}", f"值 {value} 不在区间 ({lower}, {upper}) 的容差内。", "复查变量边界。")
    x = [values[variable["id"]] for variable in data["variables"]]
    observed = {}
    for row in data["constraints"]:
        lhs = math.fsum(a * xj for a, xj in zip(row["coefficients"], x, strict=True))
        rhs = row["rhs"]
        if not _close(lhs, rhs) and (row["sense"] == "eq" or
                                     (row["sense"] == "le" and lhs > rhs) or
                                     (row["sense"] == "ge" and lhs < rhs)):
            audit.issue(f"constraint.{row['id']}", f"独立重算左侧 {lhs}，要求 {row['sense']} {rhs}。", "核对约束及提交的变量值。")
        observed[row["id"]] = lhs
    audit.checks["constraint_lhs"] = observed
    audit.objective = math.fsum(c * xj for c, xj in zip(data["objective"], x, strict=True))
    if not audit.failed() and result["outcome"] == "optimal":
        _lp_dual(audit, data, result["certificate"], audit.objective)


REVIEWERS = {"facility-location": _review_facility, "min-cost-flow": _review_flow, "linear-program": _review_lp}


def _check_result(audit, instance, result):
    kind, data = instance["kind"], instance["data"]
    outcome, solution = result["outcome"], result["solution"]
    if outcome in {"optimal", "feasible", "local_optimum"} and solution is None:
        audit.issue("solution", f"{outcome} 状态缺少解。", "提供实际解或降低状态声明。")
    if solution is not None and outcome not in {"optimal", "feasible", "local_optimum", "timeout"}:
        audit.issue("solution", f"{outcome} 状态与解向量有冲突。", "核对状态并清理不可靠解。")
    if outcome in {"unknown", "timeout", "feasible", "local_optimum", "tool_unavailable", "solver_error", "input_error"}:
        audit.uncertain("outcome", f"当前为 {outcome}，未获得独立全局结论。", "保留状态；补充求解或更强证据。")
    if outcome == "unbounded" and kind != "linear-program":
        audit.issue("outcome", "当前两个离散模型均采用有限容量和有限变量域。", "核对求解状态映射。")
    if audit.failed():
        return
    try:
        REVIEWERS[kind](audit, data, result)
    except ImportError as error:
        audit.uncertain("review.dependencies", f"本地库不可用：{error}。", "恢复评审环境后重试。")
    except (ValueError, OverflowError) as error:
        audit.issue("review.numeric", f"独立核验数值无法计算：{error}。", "核对解及乘子的有限性和尺度。")
    if audit.objective is not None and not _finite(audit.objective):
        audit.issue('objective', '重算目标值超出可表示范围。', '调整单位尺度或剔除无效数值。')
        audit.objective = None
    if audit.objective is not None:
        expected = result["objective"]
        agrees = _close(audit.objective, expected) if kind == "linear-program" else audit.objective == expected
        if not agrees:
            audit.issue("objective", f"求解报告为 {expected}，独立重算为 {audit.objective}。", "回查费用或目标系数并改用重算值。", "critical")
    if result["best_bound"] is not None:
        bound, value = result["best_bound"], result["objective"]
        maximize = kind == "linear-program" and data["sense"] == "max"
        if not _finite(bound) or not _finite(value):
            audit.issue("best_bound", "界或目标不是有限值。", "只记录有效求解界。")
        elif (bound < value if maximize else bound > value) and not _close(bound, value):
            audit.issue("best_bound", f"目标 {value} 与界 {bound} 的方向冲突。", "核查最大化/最小化方向。")
        elif not _close(result["relative_gap"], abs(value - bound) / max(1, abs(value))):
            audit.issue("relative_gap", "报告间隙与可行值和界不一致。", "按协议定义重算间隙。")


def _render(record):
    text = [f"# 独立数学评审 · {record['case_id']}", "", f"结论为 {record['verdict']}。",
            f"目标独立重算值为 {record['objective_recomputed']}。", "", "## 问题与证据", ""]
    for item in record["issues"]:
        text.extend([f"- {item['severity']} · {item['location']}。{item['evidence']}", f"  修复建议为 {item['recommendation']}"])
    if not record["issues"]:
        text.append("本次核验范围内未发现问题。")
    text.extend(["", "独立方法、约束重算值与输入哈希见同目录 review.json。"])
    return "\n".join(text)


def run(args):
    audit = Audit()
    model, model_source = read_json(args.model, "model")
    case_id = model["case_id"]
    instance = model["instance"]
    validate_instance(instance)
    inputs = [model_source]
    if model["state"] in {"blocked", "error"} or model["approval"]["status"] == "pending":
        audit.issue("model.approval", "模型待确认或阻塞，当前不能作为已获批求解的基准。", "获取团队确认和可核对的模型。")
    if instance["case_id"] != case_id:
        audit.issue("model.instance.case_id", "嵌入实例与模型标识不一致。", "提供匹配的模型与实例。", "critical")
    if args.instance is not None:
        raw, raw_source = read_json(args.instance, "instance")
        inputs.append(raw_source)
        if raw != instance or not model["inputs"] or raw_source != model["inputs"][0]:
            audit.issue("model.inputs[0]", "传入实例、嵌入实例或记录的实例哈希与路径不一致。", "使用构建模型时的原始实例。", "critical")
        else:
            audit.checks["raw_instance_fingerprint"] = "matched"
    else:
        audit.checks["raw_instance_fingerprint"] = "embedded_instance_only"
    try:
        result, source = read_json(args.result)
        inputs.append(source)
        validate("solve", result)
    except (OSError, ValueError) as error:
        audit.issue("solve_result", f"结果无法读取或不符合协议：{error}。", "重新生成有效的结果文件。")
    else:
        if result["case_id"] != case_id or (result["kind"] != instance["kind"] and result["solution"] is not None):
            audit.issue("solve_result.case_id", "求解制品与输入模型的案例或模型族不匹配。", "核对所提交的求解制品。", "critical")
        if result["inputs"] != [model_source]:
            audit.issue("solve_result.inputs[0]", "求解记录所指模型路径或 SHA-256 不匹配。", "用当前模型重新求解或提供原始快照。", "critical")
        if not audit.failed():
            _check_result(audit, instance, result)
    verdict = "fail" if audit.failed() else "partial" if audit.issues else "pass"
    state = {"fail": "error", "partial": "partial", "pass": "ok"}[verdict]
    record = envelope(args.run_id, case_id, state, inputs, [item["evidence"] for item in audit.issues])
    record.update(verdict=verdict, issues=audit.issues, checks=audit.checks, objective_recomputed=audit.objective)
    validate("review", record)
    print(write_run(args.run_id, {"review.json": record, "review.md": _render(record)}))
    return 2 if verdict == "fail" else 0


def register(subparsers):
    parser = subparsers.add_parser("review", help="Recompute and audit a solve artifact")
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--instance", type=Path)
    parser.add_argument("--run-id", required=True)
    parser.set_defaults(handler=run)
