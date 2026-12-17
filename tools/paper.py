"""Bind recorded claims to a LaTeX draft, retain compilation evidence and render every page."""
import csv
import hashlib
import math
import os
from pathlib import Path
import re
import shutil
import subprocess

from protocol import ROOT, Invalid, check_run_id, envelope, read_json, write_run


def ref(path):
    path = Path(path).resolve(strict=True)
    return {"path": path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix(),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def locate(locator):
    path = ROOT / locator["source"]
    if "pointer" in locator:
        value, _ = read_json(path)
        for raw in locator["pointer"].split("/")[1:]:
            key = raw.replace("~1", "/").replace("~0", "~")
            value = value[int(key)] if isinstance(value, list) else value[key]
        return value
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = [row for row in csv.DictReader(stream)
                if all(row.get(key) == str(value) for key, value in locator["where"].items())]
    if len(rows) != 1 or locator["field"] not in rows[0]:
        raise Invalid(f"CSV selector must locate exactly one cell: {locator}")
    return rows[0][locator["field"]]


def record_claims(plan, folder):
    records = []
    macros = {}
    for claim in plan["claims"]:
        name = claim["macro"]
        style = claim.get("format", "g")
        if not re.fullmatch(r"[A-Za-z]+", name) or name in macros or not re.fullmatch(r"g|\.[0-9]f", style):
            raise Invalid(f"Invalid or duplicate claim macro: {name}")
        if claim["sentence"].count("{value}") != 1:
            raise Invalid(f"Need exactly one value slot in claim: {name}")
        value = float(locate(claim))
        if not math.isfinite(value):
            raise Invalid(f"Nonfinite claim {name}")
        shown = format(value, style)
        macros[name] = shown
        records.append({"claim": claim, "source": ref(ROOT / claim["source"]), "value": value,
                        "display": shown, "sentence": claim["sentence"].replace("{value}", shown)})
    (folder / "claim_values.tex").write_text(
        "".join(f"\\newcommand{{\\{name}}}{{{shown}}}\n" for name, shown in macros.items()),
        encoding="utf-8")
    return records


def command(arguments, cwd, log, env, timeout=180):
    if not arguments[0]:
        log.write_text("Tool not on PATH.\n", encoding="utf-8")
        return 127
    try:
        result = subprocess.run(arguments, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=timeout, check=False)
        log.write_bytes(result.stdout)
        return result.returncode
    except subprocess.TimeoutExpired as error:
        log.write_bytes((error.stdout or b"") + b"\nProcess timed out.\n")
        return 124
    except OSError as error:
        log.write_text(f"{error}\n", encoding="utf-8")
        return 126


def run(args):
    plan, plan_ref = read_json(args.plan)
    check_run_id(args.run_id)
    output = ROOT / "runs" / args.run_id
    folder = output / "paper"
    if output.resolve() != output or output.exists():
        raise Invalid("Paper run directory must be new and inside runs/")
    (folder / "figures").mkdir(parents=True)
    refs = [plan_ref, ref(__file__)]
    for key, name in (("source", "main.tex"), ("summary", "summary.tex"), ("bibliography", "references.bib")):
        original = ROOT / plan[key]
        refs.append(ref(original))
        shutil.copyfile(original, folder / name)
    figures, figure_ref = read_json(ROOT / plan["figure_manifest"])
    refs.append(figure_ref)
    index = {entry["id"]: entry for entry in figures["figures"]}
    for figure_id in plan["figures"]:
        check_run_id(figure_id)
        original = next(item for item in index[figure_id]["outputs"] if item["path"].endswith(".pdf"))
        if ref(ROOT / original["path"]) != original:
            raise Invalid(f"Figure PDF changed after rendering: {figure_id}")
        shutil.copyfile(ROOT / original["path"], folder / "figures" / f"{figure_id}.pdf")
    claims = record_claims(plan, folder)
    extra = []
    for locator in plan.get("additional_evidence", []):
        if locate(locator) != locator["expected"]:
            raise Invalid(f"Additional evidence differs from expectation: {locator}")
        extra.append({"locator": locator, "source": ref(ROOT / locator["source"])})
    write_run(args.run_id, {"claim_evidence.json": {"claims": claims, "additional_evidence": extra,
                                                            "table_rows": plan.get("table_rows", [])}})

    env = os.environ.copy()
    env["TECTONIC_CACHE_DIR"] = str(Path(args.cache).resolve())
    engine = [shutil.which("tectonic"), "--untrusted", "--keep-logs", "--keep-intermediates"]
    if not args.fetch:
        engine.append("--only-cached")
    engine.append("main.tex")
    status = command(engine, folder, output / "compile.txt", env)
    pdf = folder / "main.pdf"
    preview = output / "preview"
    preview.mkdir()
    render = [shutil.which("pdftoppm"), "-png", "-r", "120", "paper/main.pdf", "preview/page"]
    preview_status = command(render, output, output / "render.txt", env) if status == 0 and pdf.is_file() else None
    pages = [ref(path) for path in sorted(preview.glob("page-*.png"))]
    success = status == 0 and preview_status == 0 and bool(pages)
    manifest = envelope(args.run_id, plan["case_id"], "ok" if success else "incomplete", refs,
                        [] if success else ["Consult compile.txt and render.txt for the attempted steps."])
    manifest.update({"year": plan["year"], "control_number": plan["control_number"], "scope": plan["scope"],
                     "claims": ref(output / "claim_evidence.json"), "figure_manifest": figure_ref,
                     "bundle": [ref(path) for path in (folder / "main.tex", folder / "summary.tex",
                                                        folder / "references.bib", folder / "claim_values.tex",
                                                        *sorted((folder / "figures").glob("*.pdf")))],
                     "pdf": ref(pdf) if pdf.is_file() else None, "pages": pages,
                     "compile": {"returncode": status, "argv": engine[1:], "log": ref(output / "compile.txt"),
                                 "tex_log": ref(folder / "main.log") if (folder / "main.log").exists() else None},
                     "render": {"returncode": preview_status, "argv": render[1:],
                                "log": ref(output / "render.txt") if (output / "render.txt").exists() else None}})
    write_run(args.run_id, {"paper_manifest.json": manifest})
    print(output)
    return 0 if success else 2


def register(subparsers):
    parser = subparsers.add_parser("paper", help="bind evidence, compile LaTeX and render all PDF pages")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--cache", default="runs/phase4/tectonic-cache")
    parser.add_argument("--fetch", action="store_true", help="allow Tectonic's bundle download")
    parser.set_defaults(handler=run)
