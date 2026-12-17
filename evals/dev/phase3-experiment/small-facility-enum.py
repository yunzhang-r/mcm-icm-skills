"""Independent small exhaustive development fixture implementing the trial script interface."""
import argparse
from itertools import product
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--instance", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    record = json.loads(args.instance.read_text(encoding="utf-8"))
    if record["kind"] != "facility-location":
        parser.error("Development fixture handles facility-location only")
    data = record["data"]
    facilities, customers = data["facilities"], data["customers"]
    if len(facilities) ** len(customers) > 100_000:
        parser.error("Fixture enumerator size limit exceeded")
    best = None
    candidate = None
    for sequence in product(range(len(facilities)), repeat=len(customers)):
        if any(sum(c["demand"] for c, i in zip(customers, sequence) if i == j) > f["capacity"]
               for j, f in enumerate(facilities)):
            continue
        used = set(sequence)
        cost = sum(facilities[i]["opening_cost"] for i in used)
        cost += sum(customer["demand"] * data["unit_costs"][i][j]
                    for j, (customer, i) in enumerate(zip(customers, sequence)))
        if best is None or cost < best:
            best = cost
            candidate = {"open": {f["id"]: int(i in used) for i, f in enumerate(facilities)},
                         "assignments": {c["id"]: facilities[i]["id"] for c, i in zip(customers, sequence)}}
    print(json.dumps({"outcome": "optimal" if best is not None else "infeasible",
                      "objective": best, "solution": candidate,
                      "detail": "Exhaustive assignment check for the bounded synthetic fixture."}))


if __name__ == "__main__":
    main()
