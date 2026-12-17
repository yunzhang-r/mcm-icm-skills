"""Small constructed boundary cases. No public trip archive needed."""
import pandas as pd
import pytest

from station_screen import DAYS, screen


def sample():
    rows = []
    for date in DAYS:
        for sid, minute, side in [
            ("1", 479, "start"), ("1", 480, "end"), ("2", 539, "start"),
            ("3", 540, "start"), ("4", 501, "start"), ("3000", 500, "end")
        ]:
            rows.append((date, sid, minute, side, "shared label"))
    return pd.DataFrame(rows, columns=["date", "id", "minute", "side", "Station_Name"])


def test_window_endpoints_and_boundary():
    table, audit = screen(sample(), 480, 1)
    assert audit["returns"] == dict(all=10, virtual=5, physical=5, by_day=[2]*5)
    assert table.net.to_dict() == {"1": -5, "2": 5, "3": 0, "4": 5}
    assert table.net_status.to_list() == ["out", "tie", "out", "tie"]
    assert table.net_rank.to_list() == [4, 1, 3, 1]
    table, audit = screen(sample(), 480, 2)
    assert table.net_status.to_list() == ["out", "in", "out", "in"]


def test_missing_day_not_zero():
    week = sample()
    with pytest.raises(ValueError, match="coverage"):
        screen(week[week.date != DAYS[0]], 480, 2)
