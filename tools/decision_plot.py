"""Render a comparison table at paper width. Run from the project root."""
import argparse
import csv
from decimal import Decimal
import json
import math
from pathlib import Path

import experiment
from plotter import STYLE


def read_table(manifest):
    report = json.loads(manifest.read_text(encoding="utf-8"))
    for ref in [report["input"], *report["outputs"]]:
        if experiment.ref(experiment.project_file(ref["path"])) != ref:
            raise ValueError(f"Source changed: {ref['path']}. Rebuild the comparison.")
    table = manifest.parent/"decisions.csv"
    if experiment.ref(table) not in report["outputs"]:
        raise ValueError("This table is not referenced by the comparison")
    with table.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    return report, rows


def render(manifest, out, xlabel, ylabel, metric=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    report, rows = read_table(manifest)
    metric = metric or report.get("rank_by")
    parameter = report["parameter"]
    if metric not in report["directions"] or not parameter:
        raise ValueError("A declared metric and a numeric sweep parameter are required")
    names = sorted({row["method"] for row in rows})
    if not 2 <= len(names) <= 4:
        raise ValueError("Choose two to four series for this layout")
    xs = sorted({Decimal(row[parameter]) for row in rows})
    x = list(map(float, xs))
    usable = {(r["method"], Decimal(r[parameter])): float(r[metric]) for r in rows
              if r["comparison"] in ("nondominated", "dominated")}
    if len(set(x)) != len(xs) or not all(map(math.isfinite, x + list(usable.values()))):
        raise ValueError("Rescale data before plotting to avoid loss of precision")
    if len(set(usable.values())) != len({Decimal(r[metric]) for r in rows
                                        if r["comparison"] in ("nondominated","dominated")}):
        raise ValueError("Distinct observations would coincide. Plot a rescaled difference instead.")
    if not all(any((name,k) in usable for k in xs) for name in names):
        raise ValueError("At least one series has no usable observations")
    styles = [("#006c71","o","-"),("#ac4923","s","--"),("#384e80","^","-."),("#574252","D",":")]
    with plt.style.context(str(STYLE)), plt.rc_context({"text.parse_math":False}):
        fig, ax = plt.subplots(figsize=(6.5, 3.15), layout="constrained")
        ties = [k for k in xs if all((name,k) in usable for name in names)
                and len({usable[name,k] for name in names}) == 1]
        if len(ties) == 1:
            ax.axvline(float(ties[0]), color="#767e84", linestyle=":", lw=1, zorder=1)
        for idx, name in enumerate(names):
            color, marker, line = styles[idx]
            ys = [usable.get((name,k), float("nan")) for k in xs]
            ax.plot(x,ys,color=color,marker=marker,linestyle=line,label=name,
                    markersize=9 if idx==0 else 5,markerfacecolor="white" if idx==0 else color,
                    markeredgewidth=1.4 if idx==0 else .8,linewidth=2)
        ax.set(xlabel=xlabel, ylabel=ylabel)
        ax.grid(False,axis="x")
        ax.margins(x=.05, y=.12)
        ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
        if len(x) <= 10:
            ax.set_xticks(x)
        ax.legend(loc="lower left",bbox_to_anchor=(0,1.01),borderaxespad=0,
                  ncols=2, handlelength=2.4, columnspacing=2)
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="y",length=0,pad=6)
        ax.spines["bottom"].set_color("#7d878b")
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        boxes = [t.get_window_extent(renderer) for t in ax.get_xticklabels()]
        if (any(a.overlaps(b) for a,b in zip(boxes,boxes[1:])) or
                not fig.bbox.contains(*ax.get_legend().get_window_extent(renderer).max)):
            plt.close(fig)
            raise ValueError("Labels overlap or extend beyond the panel. Shorten labels or rescale the parameter.")
        for ext in ("pdf", "svg", "png"):
            fig.savefig(out/f"comparison.{ext}", dpi=300)
        plt.close(fig)
    record = dict(source=experiment.ref(manifest), style=experiment.ref(STYLE),
                  script=experiment.ref(Path(__file__)), matplotlib=matplotlib.__version__,
                  parameter=parameter, metric=metric, labels=[xlabel,ylabel], series=names,
                  observations=len(usable), gaps=len(xs)*len(names)-len(usable),
                  interpretation="Lines link successive observations. Missing observations break lines.",
                  files=[experiment.ref(out/f"comparison.{ext}") for ext in ("pdf","svg","png")])
    experiment.write_json(out/"figure_source.json",record)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",required=True)
    parser.add_argument("--xlabel",required=True)
    parser.add_argument("--ylabel",required=True)
    parser.add_argument("--metric")
    parser.add_argument("--run-id",required=True)
    args = parser.parse_args()
    target = experiment.output_directory(args.run_id)
    render(experiment.project_file(args.manifest),target,args.xlabel,args.ylabel,args.metric)
    print(target)
