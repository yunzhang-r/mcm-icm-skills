"""Check rendered artifacts against original measurements and publication requirements."""
from collections import Counter
from math import isclose
from pathlib import Path
import re
import unicodedata
from xml.etree import ElementTree

from pypdf import PdfReader

from paper import locate, ref
from protocol import ROOT, Invalid, envelope, read_json, write_run
from review import Audit


FIGURE_LABELS = {
    "comparison": ["Total cost (cost units)"],
    "sensitivity": ["Morris mu* (response units)", "Sobol total-order index ST"],
    "network-flow": ["Arc label: flow / capacity (flow units)"],
    "heatmap": ["Directed arc", "Capacity utilization"],
    "pareto": ["Peak facility utilization (fraction)", "Total cost (cost units)"],
    "convergence": ["Enumerated candidate index", "Total cost (cost units)"],
}


def flagged(audit, location, evidence, repair, impact, severity="major"):
    audit.issue(location, evidence, repair, severity)
    audit.issues[-1]["impact"] = impact


def checked(audit, original):
    path = ROOT / original["path"]
    if not path.is_file() or ref(path)["sha256"] != original["sha256"]:
        flagged(audit, original["path"], "文件缺失或指纹不一致。", "找到原始版本或基于新输入重新生成。",
                "交付制品无法追溯。")
        return None
    return path


def same_value(actual, expected):
    if expected is None:
        return actual in (None, "")
    if type(expected) in (float, int):
        return actual not in (None, "") and isclose(float(actual), expected, rel_tol=1e-12, abs_tol=1e-12)
    return actual == expected


def read_svg_labels(path):
    document = ElementTree.parse(path)
    return Counter("".join(node.itertext()).strip()
                   for node in document.iter("{http://www.w3.org/2000/svg}text"))


def check_figure_labels(audit, naming, labels, required):
    for label in required:
        if not labels[label]:
            flagged(audit, naming, f"渲染图缺少预期标签 {label!r}。", "根据图型和原始字段修正轴、单位或说明。",
                    "读者可能误解数据含义。")


def check_comparison(audit, svg, config):
    groups = {node.get("id"): "".join(node.itertext()).strip()
              for node in ElementTree.parse(svg).iter("{http://www.w3.org/2000/svg}g")
              if node.get("id", "").startswith("cost-")}
    for panel in config["panels"]:
        import csv

        with (ROOT / panel["file"]).open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        for scenario in panel["scenarios"]:
            for index, method in enumerate(("baseline", "optimized")):
                records = [row for row in rows if row["scenario_id"] == scenario["id"] and row["method"] == method
                           and row["status"] in {"optimal", "feasible"} and row["objective"]]
                values = [float(row["objective"]) for row in records]
                expected = f"{sum(values) / len(values):g}" if values else "—"
                gid = f"cost-{scenario['id']}-{index}-{panel['title'][0]}"
                if groups.get(gid) != expected:
                    flagged(audit, gid, f"SVG 数值 {groups.get(gid)!r}，由原始指标复算为 {expected!r}。",
                            "修正柱图或缺失标注并重新导出。", "图中的成本或求解状态有误。")


def check_figures(audit, manifest):
    plan_entry = checked(audit, manifest["inputs"][0])
    if plan_entry is None:
        return
    plan, _ = read_json(plan_entry)
    definitions = {item["id"]: item for item in plan["figures"]}
    actual_ids = [item["id"] for item in manifest["figures"]]
    if Counter(actual_ids) != Counter(definitions.keys()):
        flagged(audit, "figure_manifest.figures", "已声明和已生成的图 ID 不一致。", "按原始计划重新渲染。",
                "部分图表可能缺失或重复。")
    checked_cells = 0
    for item in manifest["figures"]:
        config = definitions.get(item["id"])
        if not config:
            continue
        outputs = {Path(entry["path"]).suffix: checked(audit, entry) for entry in item["outputs"]}
        if set(outputs) != {".pdf", ".svg", ".png"}:
            flagged(audit, item["id"], "输出格式集合与交付要求不同。", "导出 PDF、SVG 和 PNG。",
                    "交付缺少预览或可编辑格式。")
        valid_sources = {entry["path"] for entry in item["sources"] if checked(audit, entry)}
        data_path = checked(audit, item["data"])
        data = read_json(data_path)[0] if data_path else None
        if data:
            for cell in data["checks"]:
                try:
                    matched = cell["source"] in valid_sources and same_value(locate(cell), cell["value"])
                except (OSError, ValueError, KeyError, IndexError):
                    matched = False
                if matched:
                    checked_cells += 1
                else:
                    flagged(audit, item["id"], f"图表源单元格有差异 {cell}。", "按原始数据重绘。",
                            "图表数值或状态无法复现。")
        if outputs.get(".svg"):
            counts = read_svg_labels(outputs[".svg"])
            kind = config["purpose"]
            expected = (config["xlabel"], "Optimized cost (cost units)") if kind == "parameter-scan" else FIGURE_LABELS[kind]
            check_figure_labels(audit, item["id"], counts, expected)
            if kind == "comparison":
                check_comparison(audit, outputs[".svg"], config)
            if data and kind == "network-flow":
                for row in data["values"]:
                    flow = locate({"source": config["result"], "pointer": f"/solution/flows/{row['id']}"})
                    if row["flow"] != flow:
                        flagged(audit, item["id"], f"弧 {row['id']} 的图数据流量与求解记录不同。",
                                "按弧 ID 更新流量。", "网络图展示的路由错误。")
                    check_figure_labels(audit, item["id"], counts, [f"{flow}/{row['capacity']}"])
    audit.checks.update(figures=len(actual_ids), source_cells=checked_cells, visual_review="requires_observation")


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).replace("\u00ad", "").split())


def check_latex(audit, source, bib):
    source = re.sub(r"(?<!\\)%[^\n]*", "", source)
    labels = Counter(re.findall(r"\\label\{([^{}]+)\}", source))
    targets = set(re.findall(r"\\(?:eqref|ref|pageref|autoref)\{([^{}]+)\}", source))
    keys = set(re.findall(r"(?m)^\s*@\w+\s*\{\s*([^,\s]+)", bib))
    cites = {key.strip() for group in re.findall(r"\\cite\w*(?:\[[^\]]*\])*\{([^{}]+)\}", source)
             for key in group.split(",")}
    for name in sorted((targets - labels.keys()) | {key for key in labels if labels[key] > 1}):
        flagged(audit, f"latex.label.{name}", "交叉引用标签缺失或重复。", "修复标签并重新编译。",
                "读者无法定位公式、图表或章节。")
    for name in sorted(cites - keys):
        flagged(audit, f"bib.{name}", "引用键在 BibTeX 中不存在。", "核实来源并同步引用键。",
                "相关事实或方法无法追溯。")
    if not re.search(r"\\documentclass\s*\[[^\]]*\b(?:12|14|17|20)pt\b", source):
        flagged(audit, "latex.documentclass", "源文件没有声明可接受的正文字号。", "从 12 pt 正文模板开始。",
                "提交可能不符合字号规定。")
    if re.search(r"\\author\s*\{\s*[^}\s]", source) or re.search(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", source):
        flagged(audit, "latex.anonymity", "可见源码包含作者字段或电子邮件。", "移除识别信息并核查 PDF。",
                "匿名提交可能泄露身份。", "critical")
    audit.checks.update(latex_labels=len(labels), bib_keys=len(keys), citations=len(cites))


def extract_pdf_pages(reader):
    """Use page coordinates so extracted words and header lines stay together."""
    return [page.extract_text(extraction_mode="layout") for page in reader.pages]


def check_pdf_content(audit, layout_pages, author, manifest, evidence):
    pages = [normalized(page) for page in layout_pages]
    summary = pages[0] if pages else ""
    if not re.search(r"\bSummary\s+Sheet\b", summary, re.I) or str(manifest["year"]) not in summary:
        flagged(audit, "pdf.page.1", "第一张 PDF 页缺当年 Summary Sheet。", "使用当年的摘要首页。",
                "提交首页格式可能无效。")
    control_number = str(manifest["control_number"])
    for number, page in enumerate(layout_pages, 1):
        first_line = next((normalized(line) for line in page.splitlines() if line.strip()), "")
        if not re.fullmatch(rf"Team\s*#\s*{re.escape(control_number)}\s+Page\s+{number}", first_line):
            flagged(audit, f"pdf.page.{number}.header", "页眉缺控制编号或正确页码。", "补齐对应页眉。",
                    "页面身份与顺序无法确认。")
    if author.strip() or any(re.search(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", page) for page in pages):
        flagged(audit, "pdf.anonymity", "PDF 作者元数据或页面电子邮件可识别身份。", "清除作者元数据和正文身份信息。",
                "匿名提交可能泄露身份。", "critical")
    ai_pages = [index for index, page in enumerate(pages, 1) if "Report on Use of AI" in page]
    main_pages = ai_pages[0] - 1 if ai_pages else len(pages)
    if not ai_pages or main_pages < 1 or "OpenAI Codex" not in pages[ai_pages[0] - 1]:
        flagged(audit, "pdf.ai_disclosure", "缺少单独的 AI 使用说明或工具标识。", "在正文和参考文献后附真实披露。",
                "AI 使用不可追溯。")
    if main_pages > 25:
        flagged(audit, "pdf.length", f"主体共 {main_pages} 页。", "将含引用的主体控制在 25 页以内。",
                "提交超出竞赛页数限制。")
    if manifest["scope"] == "synthetic_practice" and not re.search(r"\bsynthetic\b", summary, re.I):
        flagged(audit, "pdf.page.1.scope", "首页缺少合成练习标记。", "明确资料为合成开发案例。",
                "练习可能被误认为正式参赛作品。")
    main_text = " ".join(pages[:main_pages])
    for record in evidence["claims"]:
        claim = record["claim"]
        if checked(audit, record["source"]) is None:
            continue
        actual = float(locate(claim))
        display = format(actual, claim.get("format", "g"))
        sentence = normalized(claim["sentence"].replace("{value}", display))
        if not same_value(actual, record["value"]) or display != record["display"] or sentence not in main_text:
            flagged(audit, f"pdf.claim.{claim['macro']}", f"源记录对应 {sentence!r}，PDF 文本或证据表不同。",
                    "重新从原始数据生成定量结论。", "摘要或结果可能报告错误数字。", "critical")
    claims_by_name = {record["claim"]["macro"]: record for record in evidence["claims"]}
    for row in evidence.get("table_rows", []):
        left, right = (format(float(locate(claims_by_name[name]["claim"])), "g") for name in row["claims"])
        expected = f"{row['row_prefix']} {left} {right}"
        if not re.search(rf'(?<!\S){re.escape(expected)}(?=\s|$)', main_text):
            flagged(audit, "pdf.result_table", f"PDF 缺少原始证据对应的行 {expected!r}。",
                    "逐行检查方案、求解状态和原始成本。", "结果表可能与正文论断不一致。")
    for entry in evidence.get("additional_evidence", []):
        if checked(audit, entry["source"]) and locate(entry["locator"]) != entry["locator"]["expected"]:
            flagged(audit, entry["source"]["path"], "固定方案或情景状态与论断记录不同。", "复查原始实验。",
                    "可行性与鲁棒性结论不可靠。")
    audit.checks.update(pdf_pages=len(pages), main_pages=main_pages, ai_pages=ai_pages,
                        quantitative_claims=len(evidence["claims"]))


def check_paper(audit, manifest):
    bundle = {Path(item["path"]).name: checked(audit, item) for item in manifest["bundle"]}
    for item in (manifest["figure_manifest"], manifest["compile"]["log"], *manifest["pages"]):
        checked(audit, item)
    evidence_path = checked(audit, manifest["claims"])
    log_item = manifest["compile"].get("tex_log")
    if log_item and (log_path := checked(audit, log_item)):
        if re.search(r"undefined references|(?:Citation|Reference)[^\n]*undefined", log_path.read_text(encoding="utf-8", errors="replace")):
            flagged(audit, "latex.main.log", "最终编译记录中仍有未定义引用。", "修复引用并确认编译收敛。",
                    "正文引用可能显示问号。")
    if all(bundle.get(name) for name in ("main.tex", "summary.tex", "references.bib")):
        check_latex(audit, bundle["main.tex"].read_text(encoding="utf-8") + bundle["summary.tex"].read_text(encoding="utf-8"),
                    bundle["references.bib"].read_text(encoding="utf-8"))
    pdf = checked(audit, manifest["pdf"]) if manifest["pdf"] else None
    if not pdf or manifest["state"] != "ok":
        flagged(audit, "paper.pdf", "编译、渲染或实际 PDF 不完整。", "根据真实日志重新构建论文。",
                "无法验收论文 PDF。", "critical")
        return
    reader = PdfReader(pdf)
    if len(reader.pages) != len(manifest["pages"]):
        flagged(audit, "pdf.preview", "PDF 页与渲染文件数量不同。", "按实际页数重新渲染。",
                "视觉检查可能漏页。")
    if evidence_path:
        evidence, _ = read_json(evidence_path)
        pages = extract_pdf_pages(reader)
        audit.checks["pdf_text_extraction"] = "layout"
        author = str((reader.metadata or {}).get("/Author") or "")
        check_pdf_content(audit, pages, author, manifest, evidence)


def run(args):
    manifest, manifest_ref = read_json(args.manifest)
    audit = Audit()
    handler = check_figures if args.stage == "review-figures" else check_paper
    try:
        handler(audit, manifest)
    except (KeyError, IndexError, OSError, TypeError, ValueError, ElementTree.ParseError) as error:
        flagged(audit, "publication.input", f"证据无法解析：{error}", "修复输入并核查文件位置。",
                "部分自动检查未完成。")
    state = "fail" if audit.failed() else "pass_automated"
    payload = envelope(args.run_id, manifest["case_id"], state, [manifest_ref, ref(__file__)],
                       ["视觉、英语、完整符号和赛题完成度仍须人工按页复核。"])
    payload.update({"checks": audit.checks, "issues": audit.issues})
    print(write_run(args.run_id, {"publication_review.json": payload}))
    return 1 if audit.failed() else 0


def register(subparsers):
    for name in ("review-figures", "review-paper"):
        parser = subparsers.add_parser(name, help="independently compare publication artifacts with recorded evidence")
        parser.add_argument("--manifest", required=True)
        parser.add_argument("--run-id", required=True)
        parser.set_defaults(handler=run)
