"""Render verifiable, source-linked scientific figures with a noninteractive backend."""
import csv
from itertools import product
from textwrap import fill
import json
from math import isfinite
from pathlib import Path
from statistics import fmean

import experiment as io
import protocol

STYLE = protocol.ROOT / "templates/figures/research.mplstyle"
BLUE, ORANGE, GRAY = "#006AA4", "#C14D00", "#657681"


class Source:
    def __init__(self):
        self.cache = {}

    def read(self, file):
        if file not in self.cache:
            path = io.project_file(file)
            if path.suffix == ".csv":
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    data = list(csv.DictReader(stream))
            else:
                data = protocol.read_json(path)[0]
            self.cache[file] = data, io.ref(path)
        return self.cache[file][0]


def number(value):
    out = float(value)
    if not isfinite(out):
        raise protocol.Invalid("Nonfinite figure input")
    return out


def csv_check(file, where, field, expected):
    return {"source": file, "where": where, "field": field, "value": expected}


def means(source, file, scenario, method, checks):
    rows = [r for r in source.read(file) if r["scenario_id"] == scenario and r["method"] == method]
    if not rows:
        raise protocol.Invalid(f"No rows for {scenario} / {method}")
    found = []
    for row in rows:
        conditions = {k:row[k] for k in ("scenario_id","method","repetition")}
        val = number(row["objective"]) if row["objective"] else None
        checks.extend([csv_check(file,conditions,"objective",val), csv_check(file,conditions,"status",row["status"])])
        if row["status"] in {"feasible","optimal","local_optimum"}:
            found.append(val)
    return fmean(found) if found else None


def compare(plt, source, cfg):
    panels = cfg["panels"]
    fig, axes = plt.subplots(1,len(panels),figsize=(7.25,3.1),layout="constrained",squeeze=False)
    checks, values = [], []
    for ax, panel in zip(axes[0],panels,strict=True):
        items = panel["scenarios"]
        z = [[means(source,panel["file"],s["id"],method,checks) for s in items]
             for method in ("baseline","optimized")]
        ax.set_title(panel["title"],loc="left")
        ax.set_ylabel("Total cost (cost units)")
        ax.set_ylim(bottom=0,top=max(x for row in z for x in row if x is not None)*1.25)
        ax.set_xticks(range(len(items)), [fill(s["name"], width=12) for s in items], fontsize=8)
        ax.set_xlim(-0.5, len(items) - 0.5)
        for i,(vs,color,hatch,name) in enumerate(zip(z,(GRAY,BLUE),("//",None),("Baseline","Re-optimized"),strict=True)):
            for j,value in enumerate(vs):
                x=j+(-0.19 if i==0 else 0.19)
                if value is not None:
                    ax.bar(x,value,width=.34,color=color,edgecolor="0.22",linewidth=.65,hatch=hatch,
                           label=name if j==0 else None)
                    ax.text(x, value + 0.45, f"{value:g}", ha="center", fontsize=8,
                            gid=f"cost-{items[j]['id']}-{i}-{panel['title'][0]}")
                else:
                    ax.text(x, 0.75, "—", ha="center", fontsize=10,
                            gid=f"cost-{items[j]['id']}-{i}-{panel['title'][0]}")
        ax.legend(loc="upper left",ncol=2,fontsize=8)
        values.append({"panel":panel["title"],"costs":z})
    return fig, checks, values, ["Total cost (cost units)"]


def scan(plt, source, cfg):
    manifest = source.read(cfg["manifest"])
    ids = cfg["scenarios"]
    field = cfg["path"]
    checks = []
    coords = []
    for scenario in ids:
        row = next(x for x in manifest["scenarios"] if x["scenario_id"]==scenario and x["repetition"]==1)
        if row["changes"]:
            new = next(c["after"] for c in row["changes"] if c["path"]==field)
        else:
            instance = source.read(row["instance"]["path"])
            new = instance
            for key in field.strip("/").split("/"):
                new = new[int(key) if isinstance(new,list) else key]
            checks.append({"source":row["instance"]["path"],"pointer":field,"value":new})
        coords.append((new,means(source,cfg["file"],scenario,"optimized",checks)))
        if row["changes"]:
            at = manifest["scenarios"].index(row)
            ch = next(i for i,c in enumerate(row["changes"]) if c["path"]==field)
            checks.append({"source":cfg["manifest"],"pointer":f"/scenarios/{at}/changes/{ch}/after","value":new})
    coords.sort()
    fig, ax = plt.subplots(figsize=(5.6,3.0),layout="constrained")
    ax.plot(*zip(*coords),color=BLUE,marker="o",linestyle="--")
    ax.set_xticks([x for x,y in coords])
    ax.set(xlabel=cfg["xlabel"],ylabel="Optimized cost (cost units)")
    ax.set_title("Observed scenario points",loc="left")
    return fig,checks,coords,[cfg["xlabel"],"Optimized cost (cost units)"]


def sensitivity(plt, source, cfg):
    fig, axes = plt.subplots(1,2,figsize=(7.25,2.85),layout="constrained")
    checks, values = [], []
    for ax, tag, metric in zip(axes,("morris","sobol"),("mu_star","ST"),strict=True):
        file=cfg[tag]
        rows=source.read(file)
        params=[r["parameter"] for r in rows]
        estimates=[number(r[metric]) for r in rows]
        errors=[number(r[f"{metric}_conf"]) for r in rows]
        if any(c<0 for c in errors):
            raise protocol.Invalid("Negative sensitivity interval half-width")
        for p, val, err in zip(params,estimates,errors,strict=True):
            checks.extend([csv_check(file,{"parameter":p},metric,val),
                           csv_check(file,{"parameter":p},f"{metric}_conf",err)])
        ax.errorbar(estimates,range(len(params)),xerr=errors,fmt="o" if tag=="morris" else "s",
                    color=BLUE if tag=="morris" else ORANGE,capsize=4)
        ax.set_yticks(range(len(params)),params)
        ax.set_xlabel("Morris mu* (response units)" if tag=="morris" else "Sobol total-order index ST")
        ax.set_xlim(0,max(v+e for v,e in zip(estimates,errors))*1.15)
        ax.set_title(tag.title(),loc="left")
        values.append({"method":tag,"parameters":params,"estimate":estimates,"interval_half_width":errors})
    return fig,checks,values,["Morris mu* (response units)","Sobol total-order index ST"]


def flows(source,cfg):
    model=source.read(cfg["model"])
    result=source.read(cfg["result"])
    if model["instance"]["kind"]!="min-cost-flow" or result["inputs"][0]!=io.ref(io.project_file(cfg["model"])):
        raise protocol.Invalid("Network model and solve fingerprint differ")
    values=result["solution"]["flows"]
    rows=[]
    for arc in model["instance"]["data"]["arcs"]:
        a=arc.copy()
        a["flow"]=values[a["id"]]
        if not 0<=a["flow"]<=a["capacity"]:
            raise protocol.Invalid(f"Infeasible arc: {a['id']}")
        rows.append(a)
    nodes=model["instance"]["data"]["nodes"]
    for node in nodes:
        name=node["id"]
        delta=sum(a["flow"]*((a["tail"]==name)-(a["head"]==name)) for a in rows)
        if delta!=node["supply"]:
            raise protocol.Invalid(f"Infeasible balance: {name}")
    checks=[{"source":cfg["result"],"pointer":f"/solution/flows/{a['id']}","value":a["flow"]} for a in rows]
    checks += [{"source":cfg["model"],"pointer":f"/instance/data/arcs/{i}/capacity","value":a["capacity"]}
               for i,a in enumerate(rows)]
    return nodes,rows,checks


def network(plt,source,cfg):
    import networkx as nx

    nodes,rows,checks=flows(source,cfg)
    graph=nx.DiGraph()
    graph.add_nodes_from(n["id"] for n in nodes)
    graph.add_edges_from((a["tail"],a["head"]) for a in rows)
    pos=cfg.get("positions") or nx.spring_layout(graph,seed=38)
    fig,ax=plt.subplots(figsize=(6.6,3.45),layout="constrained")
    for a in rows:
        x,y=pos[a["tail"]]
        u,v=pos[a["head"]]
        used=a["flow"]>0
        ax.annotate("",xy=(u,v),xytext=(x,y),arrowprops=dict(arrowstyle="-|>",color=BLUE if used else GRAY,
                    lw=1.1+.52*a["flow"],linestyle="-" if used else "--",shrinkA=12,shrinkB=13))
        dx,dy=u-x,v-y
        dist=(dx*dx+dy*dy)**.5
        fraction = cfg.get("label_fractions", {}).get(a["id"], 0.52)
        ax.text(x + fraction * dx - .105 * dy / dist, y + fraction * dy + .105 * dx / dist,
                f"{a['flow']}/{a['capacity']}", ha="center", gid=f"arc-{a['id']}",
                va="center",fontsize=8,bbox=dict(facecolor="white",edgecolor="none",pad=.7))
    for node in nodes:
        x,y=pos[node["id"]]
        ax.scatter(x,y,s=355,facecolor="white",edgecolor="0.17",zorder=3)
        ax.text(x,y,node["id"],ha="center",va="center",weight="bold",zorder=4)
        if node["supply"]:
            ax.text(x,y-.23,f"{node['supply']:+d}",ha="center",fontsize=9)
    ax.margins(.19,.25)
    ax.set_title("Optimized network flow",loc="left")
    ax.text(.02,.02,"Arc label: flow / capacity (flow units)",transform=ax.transAxes,fontsize=9)
    ax.set_axis_off()
    return fig,checks,rows,["Arc label: flow / capacity (flow units)"]


def heatmap(plt,source,cfg):
    _,rows,checks=flows(source,cfg)
    from matplotlib import ticker
    fig,ax=plt.subplots(figsize=(6.2,2.0),layout="constrained")
    z=[a["flow"]/a["capacity"] if a["capacity"] else float("nan") for a in rows]
    im=ax.imshow([z],cmap="Greys",vmin=0,vmax=1,aspect="auto")
    for i,v in enumerate(z):
        ax.text(i,0,f"{v:.0%}" if isfinite(v) else "N/A",ha="center",va="center",color="white" if v>.57 else "black")
    ax.set_xticks(range(len(rows)),[a["id"] for a in rows])
    ax.set_yticks([0],["Nominal"])
    ax.grid(False)
    ax.set_xlabel("Directed arc")
    c=fig.colorbar(im,ax=ax,format=ticker.PercentFormatter(1))
    c.set_label("Capacity utilization")
    return fig,checks,rows,["Directed arc","Capacity utilization"]


def enumerate_facility(source,file):
    inst=source.read(file)
    if inst["kind"]!="facility-location":
        raise protocol.Invalid("Enumeration plot requires a facility instance")
    data=inst["data"]
    sites,clients=data["facilities"],data["customers"]
    if len(sites)**len(clients)>100_000:
        raise protocol.Invalid("Enumeration plot exceeds 100,000 candidates")
    records=[]
    for i,choice in enumerate(product(range(len(sites)),repeat=len(clients)),start=1):
        loads=[sum(clients[j]["demand"] for j,k in enumerate(choice) if k==s) for s in range(len(sites))]
        if any(load>site["capacity"] for load,site in zip(loads,sites,strict=True)):
            continue
        cost=sum(sites[k]["opening_cost"] for k in set(choice))+sum(
            clients[j]["demand"]*data["unit_costs"][k][j] for j,k in enumerate(choice))
        util=max(load/site["capacity"] for load,site in zip(loads,sites,strict=True) if load)
        records.append(dict(candidate=i,cost=cost,peak_utilization=util))
    if not records:
        raise protocol.Invalid("No feasible candidate for enumeration plots")
    return records


def enumeration(plt,source,cfg):
    values=enumerate_facility(source,cfg["instance"])
    fig,ax=plt.subplots(figsize=(5.6,3.0),layout="constrained")
    if cfg["purpose"]=="pareto":
        pairs=sorted({(x["peak_utilization"],x["cost"]) for x in values})
        front=[(u,c) for u,c in pairs if not any(v<=u and d<=c and (v<u or d<c) for v,d in pairs)]
        ax.scatter(*zip(*pairs),facecolor="white",edgecolor="0.5",label="Feasible objective pair")
        ax.scatter(*zip(*front),marker="D",color=BLUE,label="Nondominated")
        ax.legend(fontsize=8)
        x="Peak facility utilization (fraction)"
    else:
        best=float("inf")
        trace=[]
        for item in values:
            best=min(best,item["cost"])
            trace.append((item["candidate"],best))
        ax.step(*zip(*trace),where="post",color=BLUE)
        ax.scatter(*zip(*trace),color=BLUE,s=16)
        from matplotlib.ticker import MaxNLocator
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        x="Enumerated candidate index"
    ax.set(xlabel=x,ylabel="Total cost (cost units)")
    return fig,[],values,[x,"Total cost (cost units)"]


RENDERERS={"comparison":compare,"parameter-scan":scan,"sensitivity":sensitivity,"network-flow":network,
           "heatmap":heatmap,"pareto":enumeration,"convergence":enumeration}


def safe_label(value):
    if not isinstance(value,str) or not value.strip():
        raise protocol.Invalid("Figure caption and labels must be nonempty English text")
    return value


def run(args):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    plan,plan_ref=protocol.read_json(args.plan)
    root=io.output_directory(args.run_id)
    dest=root/"figures"
    dest.mkdir()
    manifest=[]
    with plt.style.context(str(STYLE)):
        for cfg in plan["figures"]:
            name=cfg["id"]
            protocol.check_run_id(name)
            source=Source()
            caption=safe_label(cfg["caption"])
            kind=cfg["purpose"]
            if kind not in RENDERERS:
                raise protocol.Invalid(f"No preset renderer for {kind}; supply a verified custom script")
            fig,checks,values,labels=RENDERERS[kind](plt,source,cfg)
            fig.canvas.draw()
            files=[]
            for ext in ("pdf","svg","png"):
                path=dest/f"{name}.{ext}"
                fig.savefig(path,dpi=300)
                files.append(io.ref(path))
            plt.close(fig)
            values_file=io.write_json(dest/f"{name}.json",{"values":values,"checks":checks})
            manifest.append({"id":name,"kind":kind,"sources":[v[1] for v in source.cache.values()],
                             "outputs":files,"data":io.ref(values_file),"labels":labels,"caption":caption,
                             "visual_review":"pending_manual"})
    result=protocol.envelope(args.run_id,plan["case_id"],"ok",[plan_ref,io.ref(STYLE),io.ref(Path(__file__))])
    result.update(renderer=matplotlib.__version__,dpi=300,figures=manifest)
    io.write_json(root/"figure_manifest.json",result)
    io.write(root/"captions.md","\n".join(f"- {m['id']}. {m['caption']}" for m in manifest)+"\n")
    print(root)
    return 0


def register(subparsers):
    parser=subparsers.add_parser("plot",help="Render source-linked scientific figures")
    parser.add_argument("--plan",type=Path,required=True)
    parser.add_argument("--run-id",required=True)
    parser.set_defaults(handler=run)
