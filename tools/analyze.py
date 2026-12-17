"""Package grounded text analysis as a versioned requirements handoff."""
from pathlib import Path

from protocol import Invalid, envelope, read_json, read_text, require_unique, validate, write_run


def register(subparsers):
    parser = subparsers.add_parser("analyze", help="Validate a source-anchored requirements draft")
    parser.add_argument("--source", required=True, type=Path, help="UTF-8 Markdown or plain-text prompt")
    parser.add_argument("--draft", required=True, type=Path, help="Structured requirements input")
    parser.add_argument("--run-id", required=True)
    parser.set_defaults(handler=run)


def _anchor(item, lines):
    start = item["source"]["start"]
    end = item["source"]["end"]
    if not (1 <= start <= end <= len(lines)):
        raise Invalid(f"{item['id']} source range {start}–{end} is outside requested text ({len(lines)} lines)")
    excerpt = "\n".join(lines[start - 1:end])
    if not excerpt.strip():
        raise Invalid(f"{item['id']} source range contains only whitespace")
    return {**item, "excerpt": excerpt}


def _render(record):
    output = [
        f"# 题目需求 · {record['case_id']}",
        "",
        f"状态：{record['state']}。题面路径：{record['inputs'][0]['path']}。",
        "题意的语义核对与关键判断仍由团队完成。",
    ]
    for group, label in (("subtasks", "小问与验收"), ("constraints", "硬约束")):
        output.extend(["", f"## {label}", ""])
        for item in record[group]:
            source = item["source"]
            output.extend([f"### {item['id']}", "", item["statement"], "",
                           f"题面第 {source['start']} 至 {source['end']} 行。", ""])
            output.extend("    " + line for line in item["excerpt"].splitlines())
            output.append("")
            output.extend(f"- 验收：{condition}" for condition in item.get("acceptance", []))
            output.append("")
        if not record[group]:
            output.append("暂无已定位条目。")

    output.extend(["", "## 数据需求", ""])
    output.extend(
        f"- {item['id']} · {item['description']}（单位：{item['unit']}）"
        for item in record["data_needs"]
    )
    if not record["data_needs"]:
        output.append("暂无待列数据。")

    output.extend(["", "## 歧义与待确认事项", ""])
    for ambiguity in record["ambiguities"]:
        severity = "阻塞" if ambiguity["blocking"] else "待澄清"
        output.append(f"- {ambiguity['id']} · {severity} · {ambiguity['question']}")
    if not record["ambiguities"]:
        output.append("草稿未登记歧义。")
    return "\n".join(output)


def run(args):
    if args.source.suffix.lower() not in {".md", ".txt"}:
        raise Invalid("Source must be a UTF-8 Markdown (.md) or plain-text (.txt) file")
    text, source = read_text(args.source)
    lines = text.splitlines()
    if not text.strip():
        raise Invalid("Source is empty or whitespace only")
    draft, draft_source = read_json(args.draft, "requirements-input")
    require_unique(
        draft["subtasks"] + draft["constraints"] + draft["data_needs"] + draft["ambiguities"],
        "requirement",
    )
    subtasks = [_anchor(item, lines) for item in draft["subtasks"]]
    constraints = [_anchor(item, lines) for item in draft["constraints"]]
    ambiguities = draft["ambiguities"]
    state = "ok"
    if ambiguities:
        state = "blocked" if any(item["blocking"] for item in ambiguities) else "partial"
    unresolved = [f"{item['id']} · {item['question']}" for item in ambiguities]
    record = envelope(args.run_id, draft["case_id"], state, [source, draft_source], unresolved)
    record.update(
        subtasks=subtasks, constraints=constraints, data_needs=draft["data_needs"], ambiguities=ambiguities
    )
    validate("requirements", record)
    output = write_run(args.run_id, {"requirements.json": record, "requirements.md": _render(record)})
    print(output)
    return 0
