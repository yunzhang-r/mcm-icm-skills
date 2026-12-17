"""Compare observed decisions within scenarios. No interpolation or new solves."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal, InvalidOperation
from itertools import combinations
from pathlib import Path

import experiment
from protocol import Invalid


USABLE = {"optimal", "feasible", "local_optimum", "fixed_feasible"}
RESERVED = {"record", "comparison", "dominated_by"}


def number(raw):
    if "_" in raw:
        return None
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def classify(rows, directions, parameter=None):
    """Group observations by numeric parameter and retain an auditable witness."""
    groups = defaultdict(dict)
    for record, row in enumerate(rows, 1):
        x = number(row[parameter]) if parameter else Decimal(0)
        method = row["method"].strip()
        if x is None or not method or method in groups[x]:
            raise Invalid(f"Record {record}: missing/invalid parameter or blank/duplicate method")
        row.update(record=record, method=method, dominated_by="")
        status = row["status"].strip()
        values = {key: number(row[key]) for key in directions}
        if status not in USABLE:
            row["comparison"] = "excluded_status"
        elif None in values.values():
            row["comparison"] = "excluded_metric"
        else:
            row["comparison"] = "nondominated"
        groups[x][method] = (row, values)

    for x, group in groups.items():
        for key in ("instance_sha256", "repetition", "seed", "scenario_id"):
            identifiers = {row[key].strip() for row, _ in group.values() if key in row}
            if len(identifiers) > 1 or "" in identifiers:
                raise Invalid(f"Mixed or empty {key} at {x}. Separate scenarios or replicates first.")
        # Minimize oriented values. copy_negate avoids rounding long decimals.
        vectors = {
            name: tuple(values[k] if goal=="min" else values[k].copy_negate()
                        for k, goal in directions.items())
            for name, (row, values) in group.items() if row["comparison"] == "nondominated"
        }
        # Lexicographic order puts any possible dominator first. The first
        # witness is itself nondominated, independent of the input row order.
        ordered = sorted(vectors, key=lambda k: (vectors[k], k))
        frontier = {}
        for name in ordered:
            vector = vectors[name]
            for other, alt in frontier.items():
                if alt != vector and all(a <= b for a,b in zip(alt,vector)):
                    group[name][0].update(comparison="dominated", dominated_by=other)
                    break
            else:
                frontier[name] = vector
    return groups


def rank_intervals(groups, metric, direction):
    """Compress consecutive sampled relations. Missing observations break runs."""
    names = sorted({name for group in groups.values() for name in group})
    samples = sorted(groups.items())
    for left, right in combinations(names, 2):
        active = None
        for x, group in samples:
            pair = [group.get(name) for name in (left, right)]
            if any(item is None or item[0]["comparison"].startswith("excluded") for item in pair):
                result = "gap"
            else:
                a, b = (item[1][metric] for item in pair)
                result = "tie" if a == b else "left" if (a < b) == (direction == "min") else "right"
            if active and active["relation"] == result:
                active["last_sample"] = x
                active["samples"] += 1
                continue
            if active:
                yield active
            changed = (active and result in ("left","right") and active["relation"] in ("left","right"))
            active = dict(left=left, right=right, first_sample=x, last_sample=x, samples=1,
                          relation=result, previous_opposite_sample=active["last_sample"] if changed else "")
        if active:
            yield active


def run(args):
    directions = {}
    for key in args.minimize + args.maximize:
        if key in directions or key in {"method", "status", args.parameter}:
            raise Invalid(f"Repeated or conflicting metric: {key}")
        directions[key] = "min" if key in args.minimize else "max"
    if not directions or (args.rank_by and (not args.parameter or args.rank_by not in directions)):
        raise Invalid("Choose at least one metric. Ranking needs --parameter and a declared metric.")
    path = experiment.project_file(args.input)
    source = experiment.ref(path)
    with path.open(encoding="utf-8-sig",newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        required = {"method","status",*directions}
        if args.parameter:
            required.add(args.parameter)
        if (len(set(fields)) != len(fields) or not required.issubset(fields) or RESERVED.intersection(fields)
                or "" in fields or args.parameter in {"method","status"}):
            raise Invalid(f"Check column names. Required: {sorted(required)}. Reserved: {sorted(RESERVED)}")
        rows = list(reader)
    if not rows or any(None in row or None in row.values() for row in rows):
        raise Invalid("Expected nonempty rectangular CSV")
    groups = classify(rows, directions, args.parameter)
    if args.rank_by and len({key for group in groups.values() for key in group}) < 2:
        raise Invalid("Ranking requires at least two methods")
    if source != experiment.ref(path):
        raise Invalid("Source changed during comparison")
    out = experiment.output_directory(args.run_id)
    table = experiment.write(out/"decisions.csv", experiment.csv_text(
        rows, ["record", *fields, "comparison", "dominated_by"]))
    outputs = [experiment.ref(table)]
    if args.rank_by:
        with (out/"ranking.csv").open("x", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=["left","right","first_sample","last_sample",
                                                        "samples","relation","previous_opposite_sample"])
            writer.writeheader()
            writer.writerows(rank_intervals(groups, args.rank_by, directions[args.rank_by]))
        outputs.append(experiment.ref(out/"ranking.csv"))
    counts = Counter(row["comparison"] for row in rows)
    usable = counts["dominated"] + counts["nondominated"]
    experiment.write_json(out/"comparison.json", dict(
        run_id=args.run_id, input=source, code=experiment.ref(Path(__file__)), outputs=outputs,
        directions=directions, parameter=args.parameter, rank_by=args.rank_by,
        counts=counts, groups=len(groups),
        coverage="empty" if not usable else "partial" if usable < len(rows) else "complete",
        scope="Observed candidates and sampled parameter values only. No interpolation."))
    print(out)
    return 0


def register(subparsers):
    parser = subparsers.add_parser("compare", help="Pareto screening and pairwise ranks for observed candidates")
    parser.add_argument("--input", required=True, help="Project CSV with method, status and numeric metrics")
    parser.add_argument("--min", dest="minimize", action="append", default=[], metavar="COLUMN")
    parser.add_argument("--max", dest="maximize", action="append", default=[], metavar="COLUMN")
    parser.add_argument("--parameter", help="Numeric sweep column, one observation per method and value")
    parser.add_argument("--rank-by", help="Compare pairs on one declared metric across sampled values")
    parser.add_argument("--run-id", required=True)
    parser.set_defaults(handler=run)
