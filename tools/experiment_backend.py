"""Trial worker for the project solver and deterministic comparison baselines."""
from collections import defaultdict, deque
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import model
import protocol
import solve


def facility_baseline(data):
    sites = data["facilities"]
    customers = data["customers"]
    rates = data["unit_costs"]
    capacity = [site["capacity"] for site in sites]
    opened = set()
    assignments = {}
    objective = 0
    order = sorted(range(len(customers)), key=lambda j: (-customers[j]["demand"], customers[j]["id"]))
    for j in order:
        demand = customers[j]["demand"]
        choices = [
            (rates[i][j] * demand + (site["opening_cost"] if i not in opened else 0), site["id"], i)
            for i, site in enumerate(sites) if capacity[i] >= demand
        ]
        if not choices:
            return no_candidate(f"Greedy failed to assign {customers[j]['id']}; infeasibility is not proved.")
        incremental_cost, site_id, i = min(choices)
        opened.add(i)
        capacity[i] -= demand
        assignments[customers[j]["id"]] = site_id
        objective += incremental_cost
    return candidate(
        objective,
        {"open": {site["id"]: int(i in opened) for i, site in enumerate(sites)}, "assignments": assignments},
        "Largest demand first; smallest incremental shipping plus opening charge.",
    )


def _route(start, pending, by_tail, residual):
    back = {start: None}
    queue = deque([start])
    while queue:
        tail = queue.popleft()
        if pending.get(tail, 0) > 0:
            route = []
            cursor = tail
            while back[cursor] is not None:
                source, arc_id = back[cursor]
                route.append(arc_id)
                cursor = source
            return tail, route
        for head, arc_id in by_tail[tail]:
            if head in back or residual[arc_id] == 0:
                continue
            back[head] = (tail, arc_id)
            queue.append(head)
    return None


def flow_baseline(data):
    arcs = data["arcs"]
    remaining = {a["id"]: a["capacity"] for a in arcs}
    pending = {n["id"]: -n["supply"] for n in data["nodes"] if n["supply"] < 0}
    by_tail = defaultdict(list)
    for arc in sorted(arcs, key=lambda a: (a["head"], a["id"])):
        by_tail[arc["tail"]].append((arc["head"], arc["id"]))
    for supply in sorted((n for n in data["nodes"] if n["supply"] > 0), key=lambda n: n["id"]):
        units = supply["supply"]
        while units:
            found = _route(supply["id"], pending, by_tail, remaining)
            if found is None:
                return no_candidate(f"No greedy forward route from {supply['id']}; infeasibility is not proved.")
            node, route = found
            sent = min(units, pending[node], *(remaining[edge] for edge in route))
            for edge in route:
                remaining[edge] -= sent
            pending[node] -= sent
            units -= sent
    flow = {a["id"]: a["capacity"] - remaining[a["id"]] for a in arcs}
    return candidate(
        sum(a["unit_cost"] * flow[a["id"]] for a in arcs), {"flows": flow},
        "Sequential supply nodes; forward shortest-hop route to any pending demand, no rerouting.",
    )


def candidate(objective, solution, detail):
    return {"outcome": "feasible", "objective": objective, "solution": solution, "detail": detail}


def no_candidate(detail):
    return {"outcome": "unknown", "objective": None, "solution": None, "detail": detail}


def baseline(path):
    instance, _ = protocol.read_json(path)
    model.validate_instance(instance)
    resolver = {"facility-location": facility_baseline, "min-cost-flow": flow_baseline}[instance["kind"]]
    return resolver(instance["data"])


def main(argv):
    if len(argv) == 3 and argv[1] == "baseline":
        print(json.dumps(baseline(Path(argv[2])), ensure_ascii=True, allow_nan=False))
        return 0
    if len(argv) == 4 and argv[1] == "phase2":
        output = Path(argv[3]).resolve(strict=True)
        protocol.RUNS = output
        return solve.run(SimpleNamespace(model=Path(argv[2]), run_id="backend", time_limit=None))
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
