"""Plot an audited station screen and typeset its paired window comparison."""
import argparse
import csv
import json
from pathlib import Path

import experiment
from plotter import STYLE


def read(folder):
    audit = json.loads((folder/"audit.json").read_text(encoding="utf-8"))
    checked = json.loads((folder/"recount.json").read_text(encoding="utf-8"))
    tables = []
    for key in ("base", "earlier"):
        path = folder/f"{key}.csv"
        if not experiment.ref(path)["sha256"] == audit[key]["sha256"] == checked[key]["sha256"]:
            raise ValueError("Table changed since recount")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        if len(rows) != len(set(r["id"] for r in rows)) or any(not r["id"].isdigit() for r in rows):
            raise ValueError("Need one row per numeric station ID")
        for r in rows:
            for field in ("departures", "returns", "net", "departures_rank", "net_rank"):
                r[field] = int(r[field])  # missing numbers must never be interpreted as zero
            if r["departures"] - r["returns"] != r["net"]:
                raise ValueError("Inconsistent outflow")
        tables.append({r["id"]: r for r in rows})
    if set(tables[0]) != set(tables[1]) or audit["base"]["slots"] != audit["earlier"]["slots"]:
        raise ValueError("Time comparison needs the same stations and capacity")
    return audit, *tables


def union(rows):
    return sorted((r for r in rows.values() if "out" != r["departures_status"] or "out" != r["net_status"]),
                  key=lambda r: (r["net_rank"], r["id"]))


def chart(rows, slots, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    n = len(rows)
    last = max(max(r["net_rank"], r["departures_rank"]) for r in rows)
    if n > 13 or last > 14:
        raise ValueError("Use two numeric rank columns for more rows or wider gaps")
    ink, accent = "#162f44", "#006d68"
    with plt.style.context(str(STYLE)), plt.rc_context({"text.parse_math": False}):
        fig = plt.figure(figsize=(6.58, .276*n + .95))
        ax = fig.add_axes([.003, .005, .994, .99])
        ax.set(xlim=(0, 100), ylim=(-1.35, n+1.9))
        ax.axis("off")

        def label(x, y, text, align="left", bold=False, color=ink, size=9.4):
            return ax.text(x, y, str(text), va="center", ha=align, fontsize=size,
                           weight="bold" if bold else "normal", color=color)

        def position(rank):
            return 42 + (rank-1) * 35/max(1, last-1)

        def pair(x, y, net=False):
            ax.plot(x, y, marker="s" if net else "o", markerfacecolor=accent if net else "white",
                    markersize=5.0 if net else 10, markeredgewidth=.9 if net else 1.25,
                    markeredgecolor=accent if net else ink, zorder=4 if net else 3)

        cut = position(slots + .5)
        ax.fill_between([40, cut], -.52, n-.48, color="#e7f2f1")
        ax.plot([cut, cut], [-.52, n-.48], color=ink, lw=1, ls="--")
        for j in range(1, last+1):
            label(position(j), n+.04, j, "center", j <= slots, size=8.6)
        label(.2, n+.04, "ID", bold=True)
        label(9, n+.04, "Station", bold=True)
        for x, title in zip((84, 91, 98), ("Out", "Back", "Net")):
            label(x, n+.04, title, "center", True, size=9)
        label(.2, n+1.25, "Rank 1 goes first", bold=True, size=10.5)
        pair(42, n+1.25)
        label(45, n+1.25, "Departures")
        pair(66, n+1.25, True)
        label(69, n+1.25, "Net outflow")
        ax.plot([0, 100], [n+.68]*2, color=ink, lw=.8)
        ax.plot([0, 100], [n-.48]*2, color=ink, lw=.8)
        names = []
        for j, row in enumerate(rows):
            y = n-1-j
            label(.2, y, row["id"], size=9)
            names.append(label(9, y, row["name"], size=9.1))
            ax.plot([0, 100], [y-.5]*2, color="#cbd4d9", lw=.55)
            x1, x2 = (position(row[score+"_rank"]) for score in ("departures", "net"))
            ax.plot([x1, x2], [y]*2, color="#70818a", lw=1.3)
            pair(x1, y)
            pair(x2, y, True)
            for x, field in zip((84, 91, 98), ("departures", "returns", "net")):
                label(x, y, row[field], "center", field == "net")
        label(.2, -1, f"Dashed line after rank {slots}. Equal scores share a rank. Counts cover five mornings.",
              size=9)
        fig.canvas.draw()
        if any(t.get_window_extent().x1 > ax.transData.transform((39.8, 0))[0] for t in names):
            raise ValueError("Use shorter labels with an ID lookup")
        for ext in ("pdf", "svg", "png"):
            fig.savefig(out/f"priority.{ext}", dpi=300, metadata={"Creator": "station_plot.py"})
        plt.close(fig)
    return matplotlib.__version__


def span(details):
    return "--".join(f"{v//60:02}:{v%60:02}" for v in (details["start"], details["end"]))


def paired(audit, base, early, out):
    ids = sorted((i for i in base if base[i]["net_status"] != "out" or early[i]["net_status"] != "out"),
                 key=lambda i: (base[i]["net_rank"], i))
    lines = [r"\begin{tabular}{l rrl rrl}", r"\hline",
             r"Station & \multicolumn{3}{c}{" + span(audit["base"]) + r"} & \multicolumn{3}{c}{"
             + span(audit["earlier"]) + r"} \\",
             r"ID & Net & Rank & Call & Net & Rank & Call \\ \hline"]
    for i in ids:
        cells = [i]
        for r in (base[i], early[i]):
            cells.extend([str(r["net"]), str(r["net_rank"]), r["net_status"]])
        lines.append(" & ".join(cells) + r" \\")
    lines.extend([r"\hline", r"\end{tabular}"])
    (out/"window.tex").write_text("\n".join(lines)+"\n", encoding="utf-8")
    return ids


def render(folder, out):
    audit, base, early = read(folder)
    rows = union(base)
    version = chart(rows, audit["base"]["slots"], out)
    ids = paired(audit, base, early, out)
    experiment.write_json(out/"figure_source.json", dict(
        source=[experiment.ref(folder/name) for name in ("base.csv", "earlier.csv", "audit.json", "recount.json")],
        style=experiment.ref(STYLE), script=experiment.ref(Path(__file__)), matplotlib=version,
        figure1=[r["id"] for r in rows], table1=ids, slots=audit["base"]["slots"],
        filter="Union including cutoff ties. Figure by rule, table by window. Competition ranks.",
        outputs=[experiment.ref(out/name) for name in ("priority.pdf", "priority.svg", "priority.png", "window.tex")]))
    return audit, base, early


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_run")
    parser.add_argument("output_run")
    args = parser.parse_args()
    render(experiment.project_file(f"runs/{args.data_run}/audit.json").parent, experiment.output_directory(args.output_run))
