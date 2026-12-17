"""Bind two verified sensitivity cases to a shared English practice note."""
import argparse
import json
from pathlib import Path
import shutil

import experiment
from station_plot import render, span

TEMPLATES = Path("templates/paper")
BASE_HASH = "b8a3086e70921fc4084c863746a5cbee2819091d0092d8ce2f257e78fcbee1b7"
CHECKED = {450: "5179658a21e592874272338e90333865de52a028964960f7e52b1ca2b2125ae1",
           420: "a3f4353d25d7f2cada8eb5addfe0cc2433990d16e74b205a31d586ea390107cd"}


def bind(audit, base, early, out, profiles):
    a, b = audit["base"], audit["earlier"]
    start = b["start"]
    if (a["sha256"] != BASE_HASH or a["start"] != 480 or a["slots"] != 5
            or b["sha256"] != CHECKED.get(start) or audit["dates"] != [f"2024-06-0{i}" for i in range(3, 8)]):
        raise ValueError("New evidence: review recommendations, wording and source locations before reusing this note.")
    common = sorted(i for i in base if base[i]["net_status"] == early[i]["net_status"] == "in")
    if common == ["3053", "3203"] and start == 450:
        finding = "Only 3203 and 3053 have guaranteed places in both lists."
        reason = ("Departures stay at 46. Five fewer returns account for the entire increase. "
                  "Three stations share third place at 24 and all three fit.")
    elif not common and start == 420:
        finding = "None of the four definite choices at 08:00 has a guaranteed place in the earlier list."
        reason = ("Departures fall by eight and returns by nine. The score rises by only one, "
                  "but the cutoff also falls from 22 to 16.")
    else:
        raise ValueError("Changed common stations")
    ids = sorted((i for i in early if early[i]["net_status"] == "in"), key=lambda i:(early[i]["net_rank"],i))
    memo = "For the earlier shift, check " + ", ".join(ids[:-1]) + " and " + ids[-1] + "."
    if profiles["3012"] != [5, 2, 2, 10, 3] or profiles["3034"] != [5, 6, 0, 7, 4]:
        raise ValueError("Check daily comparison")
    fields = dict(DailyA=", ".join(map(str, profiles["3012"])), DailyB=", ".join(map(str, profiles["3034"])),
                  Candidates=a["candidates"], PhysicalOut=f"{a['departures']['physical']:,}",
                  PhysicalBack=f"{a['returns']['physical']:,}", VirtualBack=a["returns"]["virtual"],
                  EarlyWindow=span(b), EarlyCut=b["net_boundary"]["score"], WindowFinding=finding,
                  EarlyReason=reason, EarlyAction=memo)
    for prefix, row in (("Busy", base["3032"]), ("Task", base["3053"]), ("Early", early["3032"])):
        for suffix, key in (("Out","departures"), ("Back","returns"), ("Net","net"), ("Rank","net_rank")):
            fields[prefix+suffix] = row[key]
    experiment.write(out/"counts.tex", "".join("\\newcommand{\\"+k+"}{"+str(v)+"}\n" for k,v in fields.items()))
    experiment.write_json(out/"claim_source.json", dict(
        binding=experiment.ref(Path(__file__)), fields=fields,
        selectors={"DailyA/B": "recount.json daily_base_net 3012/3034",
                   "Busy": "base.csv id 3032", "Task": "base.csv id 3053", "Early": "earlier.csv id 3032",
                   "WindowFinding": "intersection where net_status=in", "EarlyAction": "earlier.csv net_status=in",
                   "EarlyCut": "audit.earlier.net_boundary.score", "Physical": "audit.base departures/returns.physical",
                   "VirtualBack": "audit.base.returns.virtual", "Candidates": "audit.base.candidates"},
        inputs=[experiment.ref(out/"figure_source.json"),experiment.ref(out/"counts.tex")]))


def build(data_run, output_run, proof):
    folder = experiment.project_file(f"runs/{data_run}/audit.json").parent
    out = experiment.output_directory(output_run)
    audit, base, early = render(folder, out)
    profiles = json.loads((folder/"recount.json").read_text(encoding="utf-8"))["daily_base_net"]
    bind(audit, base, early, out, profiles)
    files = ["station-layout.tex", "station-results.tex"]
    if proof:
        experiment.write(out/"main.tex", "\\input{station-layout.tex}\n\\begin{document}\n"
                         "\\input{station-results.tex}\n\\end{document}\n")
    else:
        files.extend(["station-note.tex", "station-sources.bib"])
    for name in files:
        shutil.copyfile(TEMPLATES/name, out/("main.tex" if name == "station-note.tex" else name))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_run")
    parser.add_argument("output_run")
    parser.add_argument("--proof", action="store_true")
    args = parser.parse_args()
    build(args.data_run, args.output_run, args.proof)
