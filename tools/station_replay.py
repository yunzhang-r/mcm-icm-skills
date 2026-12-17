"""Historical station check. Run from the project root with .venv Python."""
from collections import Counter
import csv
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from platform import python_version

import pandas as pd

raw = Path("runs/paper-quality/d/raw/indego-trips-2024-q2.zip")
week = Path("runs/pq-week/trips.csv")
stations = (3012, 3034)
print("Python", python_version(), "pandas", pd.__version__)
for path in (raw, week, Path(__file__)):
    print(path.name, sha256(path.read_bytes()).hexdigest())

# Primary calculation from the published quarter, with each endpoint timed separately.
trips = pd.read_csv(raw, usecols=["start_time", "end_time", "start_station", "end_station"])
profiles = {}
for endpoint in ("start", "end"):
    dates = pd.to_datetime(trips[endpoint + "_time"], format="%m/%d/%Y %H:%M")
    ids = trips[endpoint + "_station"]
    keep = ids.isin(stations) & dates.between("2024-06-03", "2024-06-08", inclusive="left") & (dates.dt.hour == 8)
    profiles[endpoint] = Counter(zip(ids[keep], dates[keep].dt.day, dates[keep].dt.minute))

# Cross-check using the existing weekly extract, raw event order and inventory enumeration.
events = Counter()
with week.open(encoding="utf-8-sig", newline="") as source:
    for row in csv.DictReader(source):
        for side in ("start", "end"):
            station = int(row[side + "_station"])
            if station in stations:
                stamp = datetime.strptime(row[side + "_time"], "%m/%d/%Y %H:%M")
                if stamp.strftime("%Y-%m") == "2024-06" and 3 <= stamp.day <= 7 and stamp.hour == 8:
                    events[station, stamp.day, stamp.minute, side] += 1

def sufficient(stock, changes):
    for delta in changes:
        stock += delta
        if stock < 0:
            return False
    return True

print("station day departures returns net min_opening_if_returns_first min_opening_if_departures_first")
for station in stations:
    total = 0
    for day in range(3, 8):
        balance = low = high = starts = ends = 0
        for minute in range(60):
            key = station, day, minute
            a, b = (profiles[s][key] for s in ("start", "end"))
            assert (a,b) == (events[*key, "start"], events[*key, "end"])
            high = max(high, balance + a)
            balance += a - b
            low = max(low, balance)
            starts += a
            ends += b
        for order, expected in ((("end","start"),low), (("start","end"),high)):
            changes = [1 if side == "end" else -1 for m in range(60) for side in order
                       for _ in range(events[station, day, m, side])]
            assert next(i for i in range(starts + 1) if sufficient(i, changes)) == expected
        print(station, day, starts, ends, balance, low, high)
        total += balance
    assert total == 22
print("Both stations and all dates agree. Deterministic, no random seed.")
