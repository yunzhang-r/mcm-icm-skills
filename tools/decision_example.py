"""Build the two-warehouse teaching example offline. For other data use decision_plot.py."""
import argparse
import json
from decimal import Decimal
from itertools import product
from pathlib import Path
import os
import shutil
import subprocess

from pypdf import PdfReader

import experiment
from decision_plot import render
from protocol import ROOT


def prove(rows):
    # Original synthetic inputs from knowledge/methods/model-choice.md.
    demand = (3, 3, 2)
    allocations = {}
    for a in product(*(range(n+1) for n in demand)):
        b = tuple(n-q for n,q in zip(demand,a))
        if sum(a) <= 5 and sum(b) <= 4:
            cost = sum(q*p for q,p in zip(a,(1,4,5))) + sum(q*p for q,p in zip(b,(4,1,1)))
            splits = sum(q>0 and r>0 for q,r in zip(a,b))
            allocations[a] = (cost,splits)
    shared = min(c for c,s in allocations.values() if s)
    whole = min(c for c,s in allocations.values() if not s)
    assert allocations[3,1,0] == (shared,1) and allocations[3,0,2] == (whole,0)
    assert not any(sum(a)<=4 and s==0 for a,(c,s) in allocations.items())
    tie = whole-shared
    seen = set()
    for r in rows:
        k = Decimal(r["fee"])
        name = r["method"]
        if name not in ("Share","Whole") or not k.is_finite() or k<0:
            raise ValueError("Unexpected plan or invalid fee")
        share = name=="Share"
        cost = shared+k if share else whole
        expected = "dominated" if share and k>=tie else "nondominated"
        if (Decimal(r["cost"])!=cost or Decimal(r["split_orders"])!=int(share)
                or r["comparison"]!=expected or (k,name) in seen):
            raise ValueError(f"Row {r['record']} does not match this worked example")
        seen.add((k,name))
    fees = {k for k,_ in seen}
    if len(seen)!=2*len(fees) or tie not in fees or not min(fees)<tie<max(fees):
        raise ValueError("The worked example needs both plans at the tie and on either side")
    return dict(Plans=len(allocations), SharedCost=shared, WholeCost=whole, FeeTie=tie)


def build(args):
    manifest = experiment.project_file(args.manifest)
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    if meta["parameter"] != "fee" or meta["directions"] != {"cost":"min", "split_orders":"min"}:
        raise ValueError("Use the two-warehouse fee comparison with cost and split_orders minimized")
    out = experiment.output_directory(args.run_id)
    rows = render(manifest,out,"Coordination fee per split order (cost units)","Total cost (cost units)","cost")
    values = prove(rows)
    experiment.write(out/"values.tex","".join("\\newcommand{\\"+key+"}{"+str(v)+"}\n" for key,v in values.items()))
    inputs = [manifest, Path(__file__), ROOT/"knowledge/methods/model-choice.md"]
    for src in ("decision-page.tex","decision.tex"):
        inputs.append(ROOT/"templates/paper"/src)
        shutil.copyfile(inputs[-1],out/src)
    env = dict(os.environ,TECTONIC_CACHE_DIR=str(Path(args.cache).resolve()))
    for log,cmd in [
        ("compile.txt",["tectonic","--only-cached","--untrusted","--keep-logs","decision-page.tex"]),
        ("preview.txt",["pdftoppm","-r","120","-png","decision-page.pdf","page"])]:
        with (out/log).open("xb") as f:
            result = subprocess.run(cmd,cwd=out,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=120)
        if result.returncode:
            raise ValueError(f"Build failed, see {out/log}")
    pages = PdfReader(out/"decision-page.pdf").pages
    if len(pages)!=1 or "??" in pages[0].extract_text():
        raise ValueError("Inspect page count or unresolved references")
    files = ["values.tex","figure_source.json","decision-page.pdf","page-1.png"]
    experiment.write_json(out/"example.json",dict(values=values,inputs=[experiment.ref(p) for p in inputs],
                                                   files=[experiment.ref(out/f) for f in files]))
    print(out)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",required=True)
    parser.add_argument("--run-id",required=True)
    parser.add_argument("--cache",default="runs/phase4/tectonic-cache")
    build(parser.parse_args())
