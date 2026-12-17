"""Indego development case. Run at project root. See docs/PAPER_QUALITY_D.md."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pandas as pd

from protocol import check_run_id

RAW = Path("runs/paper-quality/d/raw")
FILES = {
    "2024/07/indego-trips-2024-q2.zip": "1839bee9a1b82bdfbd84dd6ab147e439354f2d92e11f380d56fd6bb0ded07e0f",
    "2026/10/indego-stations-2026-10-15.csv": "3fa5ba2efa53d384373bd8118c7d17ef754c0a660768746e5154d8892948d5ab",
}
BASE = "https://www.rideindego.com/wp-content/uploads/"
SIDES = ("start", "end")
VIRTUAL = "3000"
DAYS = pd.date_range("2024-06-03", periods=5)
FORMAT = "%m/%d/%Y %H:%M"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def extract(folder):
    files = [RAW / Path(key).name for key in FILES]
    for path, expected in zip(files, FILES.values()):
        if digest(path) != expected:
            raise ValueError(f"New snapshot: review fields, dates, license and hashes for {path}")
    fields = ["trip_id", "start_time", "end_time", "start_station", "end_station"]
    trips = pd.read_csv(files[0], usecols=fields, dtype=str, keep_default_na=False)[fields]
    stations = pd.read_csv(files[1], dtype=str, keep_default_na=False)
    blank = stations.eq("").all(axis=1)
    stations = stations.loc[~blank, ["Station_ID", "Station_Name"]].copy()
    for frame in (trips, stations):
        for col in frame:
            frame[col] = frame[col].str.strip()
    if not stations.Station_ID.is_unique or stations.eq("").any().any():
        raise ValueError("Station lookup is ambiguous or incomplete")
    if stations.set_index("Station_ID").at[VIRTUAL, "Station_Name"] != "Virtual Station":
        raise ValueError("Check virtual ID")
    if not trips.trip_id.is_unique or trips.trip_id.eq("").any():
        raise ValueError("Missing or repeated trip key, review before slicing")
    times = [pd.to_datetime(trips[f"{side}_time"], format=FORMAT) for side in SIDES]
    if any(x.isna().any() for x in times):
        raise ValueError("Missing time prevents assigning the event")
    elapsed = (times[1] - times[0]).dt.total_seconds() / 60
    inside = [x.dt.normalize().isin(DAYS) for x in times]
    keep = inside[0] | inside[1]
    unusual = (elapsed < 1) | (elapsed > 1440)
    audit = dict(quarter=len(trips), week=int(keep.sum()), outside=int((~keep).sum()),
                 start_only=int((inside[0] & ~inside[1]).sum()), end_only=int((inside[1] & ~inside[0]).sum()),
                 time_ranges=[[str(x.min()), str(x.max())] for x in times],
                 below_minute=int((elapsed < 1).sum()), over_day=int((elapsed > 1440).sum()),
                 blank_rows=int(blank.sum()), stations=len(stations),
                 shared_names=int((stations.groupby("Station_Name").size() > 1).sum()))
    for side in SIDES:
        ids = trips[side + "_station"]
        audit[side] = dict(missing=int(ids.eq("").sum()), virtual=int(ids.eq(VIRTUAL).sum()),
                           unknown=sorted(set(ids) - {""} - set(stations.Station_ID)))
        if audit[side]["missing"] or audit[side]["unknown"]:
            raise ValueError(f"Resolve or bound unlocated events: {audit[side]}")
    trips.loc[unusual].assign(elapsed_minutes=elapsed[unusual]).to_csv(folder/"elapsed_flags.csv", index=False)
    stations.loc[stations.Station_Name.duplicated(False)].to_csv(folder/"name_flags.csv", index=False)
    trips.loc[keep].to_csv(folder/"trips.csv", index=False)
    stations.to_csv(folder/"stations.csv", index=False)
    return audit


def clean(folder):
    plan = dict(schema_version="1.0", case_id="indego-week", sources=[], datasets=[], searches=[
        dict(id="local-time", query="Indego trip data local time station list", scope="Indego and OpenDataPhilly",
             status="completed", notes="See docs/PAPER_QUALITY_D.md for City license, coverage and file dates.")])
    for name, key, url in zip(("trips", "stations"), ("trip_id", "Station_ID"), FILES):
        path = folder / f"{name}.csv"
        plan["sources"].append(dict(
            id=name, classification="real", path=path.as_posix(), origin=BASE + url,
            version=FILES[url], retrieved_at="2026-12-16", license="City of Philadelphia License (internal analysis)",
            evidence="Indego CSV projection in tools/station_screen.py, original archive hashes in audit.json"))
        columns = []
        for column in pd.read_csv(path, nrows=0).columns:
            unit = "local_minute" if column.endswith("_time") else ("label" if column == "Station_Name" else "id")
            columns.append(dict(name=column, type="string", input_unit=unit, unit=unit, factor=1,
                                missing="error", outlier="error"))
        plan["datasets"].append(dict(id=name, source_id=name, key=[key], columns=columns, duplicate_policy="error"))
    save(folder/"plan.json", plan)
    run = folder.name + "-clean"
    for args in (["data", "--plan", folder/"plan.json", "--run-id", run],
                 ["review-data", "--manifest", Path("runs")/run/"data_manifest.json", "--run-id", folder.name+"-review"]):
        subprocess.run([sys.executable, "-B", "tools/mcm.py", *args], check=True)
    return Path("runs") / run / "cleaned_data"


def events(cleaned):
    trips = pd.read_csv(cleaned/"trips.csv", dtype=str, keep_default_na=False)
    lookup = pd.read_csv(cleaned/"stations.csv", dtype=str, keep_default_na=False)
    parts = []
    for side in SIDES:
        part = trips[["trip_id", f"{side}_station", f"{side}_time"]].copy()
        part.columns = ["trip", "id", "time"]
        part["time"] = pd.to_datetime(part.time, format=FORMAT)
        part["side"] = side
        parts.append(part)
    both = pd.concat(parts, ignore_index=True)
    both["date"] = both.time.dt.normalize()
    both["minute"] = both.time.dt.hour * 60 + both.time.dt.minute
    week = both[both.date.isin(DAYS)]
    joined = week.merge(lookup, left_on="id", right_on="Station_ID", how="left", validate="many_to_one")
    if len(joined) != len(week) or joined.Station_Name.isna().any():
        raise ValueError("Check station join")
    return joined


def screen(week, start, slots):
    """Use a fixed all-day station universe. Keep all boundary ties visible."""
    active = week[week.id != VIRTUAL]
    names = active.drop_duplicates("id").set_index("id").Station_Name.sort_index()
    window = week[(week.minute >= start) & (week.minute < start + 60)]
    daily = window.groupby(["date", "side"]).size().unstack().reindex(index=DAYS, columns=SIDES)
    if daily.isna().any().any() or len(names) < slots:
        raise ValueError("Incomplete coverage or insufficient candidates")
    table = names.to_frame("name")
    audit = dict(start=start, end=start+60, slots=slots, candidates=len(names))
    for side, label in zip(SIDES, ("departures", "returns")):
        counts = window.loc[window.side == side, "id"].value_counts()
        table[label] = counts.reindex(names.index, fill_value=0)
        audit[label] = dict(all=int(counts.sum()), virtual=int(counts.get(VIRTUAL, 0)),
                            physical=int(table[label].sum()), by_day=[int(v) for v in daily[side]])
    table["net"] = table.departures - table.returns
    for score in ("departures", "net"):
        values = table[score]
        cutoff = int(values.nlargest(slots).min())
        table[score+"_rank"] = values.rank(method="min", ascending=False).astype(int)
        table[score+"_status"] = "out"
        tied = int((values == cutoff).sum())
        open_slots = slots - int((values > cutoff).sum())
        table.loc[values >= cutoff, score+"_status"] = "in"
        if tied > open_slots:
            table.loc[values == cutoff, score+"_status"] = "tie"
        audit[score+"_boundary"] = dict(score=cutoff, tied=tied, places=open_slots)
    return table, audit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id")
    parser.add_argument("--slots", type=int, default=5)
    parser.add_argument("--earlier", type=int, default=450, help="minutes after midnight, one-hour window")
    args = parser.parse_args()
    check_run_id(args.run_id+"-review")
    check_run_id(args.run_id)
    if args.slots < 1 or not 0 <= args.earlier < 480:
        parser.error("positive slots and earlier start between 0 and 479 required")
    folder = Path("runs") / args.run_id
    folder.mkdir(exist_ok=False)
    audit = extract(folder)
    audit.update(files=FILES, script=digest(Path(__file__)), python=sys.version, pandas=pd.__version__,
                 dates=[str(day.date()) for day in DAYS])
    cleaned = clean(folder)
    week = events(cleaned)
    audit["week_events"] = len(week)
    flags = set(pd.read_csv(folder/"elapsed_flags.csv", dtype=str).trip_id)
    for name, start in (("base", 480), ("earlier", args.earlier)):
        table, details = screen(week, start, args.slots)
        here = week[week.minute.between(start, start+59)]
        details["flagged_events"] = int(here.trip.isin(flags).sum())
        table.to_csv(folder/f"{name}.csv")
        details["sha256"] = digest(folder/f"{name}.csv")
        audit[name] = details
    save(folder/"audit.json", audit)


if __name__ == "__main__":
    main()
