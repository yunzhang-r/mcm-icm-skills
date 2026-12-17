"""Independent raw-file recount of the Philadelphia development example (standard library)."""
from collections import Counter
import csv
from datetime import datetime, timedelta
import hashlib
from io import TextIOWrapper
import json
from pathlib import Path
import sys
from zipfile import ZipFile


def recount(folder):
    audit = json.loads((folder/"audit.json").read_text(encoding="utf-8"))
    source = Path("runs/paper-quality/d/raw/indego-trips-2024-q2.zip")
    if hashlib.sha256(source.read_bytes()).hexdigest() != audit["files"]["2024/07/" + source.name]:
        raise ValueError("Source changed")
    days = {f"6/{d}/2024" for d in range(3, 8)}
    windows = {"base": 480, "earlier": audit["earlier"]["start"]}
    counts = {w: [Counter(), Counter()] for w in windows}
    daily = Counter()
    candidates = set()
    sample = None
    seen = set()
    day_events = 0
    with ZipFile(source) as z, z.open("indego-trips-2024-q2.csv") as raw:
        for row in csv.DictReader(TextIOWrapper(raw, encoding="utf-8-sig")):
            for k, side in enumerate(("start", "end")):
                stamp = row[side + "_time"]
                if stamp.split()[0] not in days:
                    continue
                day_events += 1
                seen.add(row["trip_id"])
                t = datetime.strptime(stamp, "%m/%d/%Y %H:%M")
                sid = row[side + "_station"]
                candidates.add(sid)
                for name, first in windows.items():
                    left = datetime.combine(t.date(), datetime.min.time()) + timedelta(minutes=first)
                    if left <= t < left + timedelta(hours=1):
                        counts[name][k][sid] += 1
                        if name == "base" and sid != "3000":
                            daily[sid, t.day] += 1 if k == 0 else -1
                        if name == "base" and k and sample is None and sid != "3000":
                            begin = datetime.strptime(row["start_time"], "%m/%d/%Y %H:%M")
                            if left - timedelta(minutes=10) <= begin < left:
                                sample = {key: row[key] for key in (
                                    "trip_id", "start_time", "start_station", "end_time", "end_station")}
    candidates.discard("3000")
    if day_events != audit["week_events"] or len(seen) != audit["week"]:
        raise ValueError("Slice mismatch")
    results = dict(crossing=sample, candidates=len(candidates), week_events=day_events)
    for name, (outgoing, incoming) in counts.items():
        file = folder / (name + ".csv")
        with file.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        if len(rows) != len(candidates) or {r["id"] for r in rows} != candidates:
            raise ValueError(f"{name} candidate mismatch")
        for column, counter in zip(("departures", "returns"), (outgoing, incoming)):
            recorded = audit[name][column]
            if (counter.total(), counter["3000"], counter.total()-counter["3000"]) != (
                recorded["all"], recorded["virtual"], recorded["physical"]):
                raise ValueError("Virtual count mismatch")
        for r in rows:
            i = r["id"]
            if (int(r["departures"]), int(r["returns"]), int(r["net"])) != (
                outgoing[i], incoming[i], outgoing[i]-incoming[i]):
                raise ValueError(f"{name} {i}: event mismatch")
        for score in ("departures", "net"):
            values = [int(r[score]) for r in rows]
            for r in rows:
                v = int(r[score])
                higher = sum(x > v for x in values)
                limit = audit[name]["slots"]
                status = "out" if higher >= limit else ("tie" if higher + values.count(v) > limit else "in")
                if (int(r[score+"_rank"]), r[score+"_status"]) != (higher+1, status):
                    raise ValueError(f"{name} {r['id']} {score}: check tie")
        results[name] = dict(rows=len(rows), departures=outgoing.total(), returns=incoming.total(),
                             sha256=hashlib.sha256(file.read_bytes()).hexdigest())
        if results[name]["sha256"] != audit[name]["sha256"]:
            raise ValueError("Table revision not recorded")
        if name == "base":
            profiles = {i: [daily[i, d] for d in range(3, 8)] for i in sorted(candidates)}
            if any(sum(profiles[r["id"]]) != int(r["net"]) for r in rows):
                raise ValueError("Daily totals disagree with pooled net")
            results["daily_base_net"] = profiles
    results["reviewer_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    with (folder/"recount.json").open("x", encoding="utf-8") as stream:
        json.dump(results, stream, indent=2)
    print(results)


if __name__ == "__main__":
    recount(Path(sys.argv[1]))
