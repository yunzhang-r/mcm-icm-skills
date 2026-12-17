"""Create a reproducible, offline data-cleaning and citation evidence package."""
import copy
import csv
from decimal import Decimal, InvalidOperation, localcontext
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from io import BytesIO, StringIO
import json
from pathlib import Path
import tempfile
import unicodedata
import zipfile

import protocol
from protocol import Invalid, envelope, read_json, require_unique, validate


def register(subparsers):
    command = subparsers.add_parser("data", help="prepare local data and source evidence")
    command.add_argument("--plan", type=Path, required=True)
    command.add_argument("--run-id", required=True)
    command.set_defaults(handler=run)


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def _reference(path, raw):
    path = Path(path)
    label = path.relative_to(protocol.ROOT) if path.is_relative_to(protocol.ROOT) else path
    return {"path": label.as_posix(), "sha256": sha256(raw).hexdigest()}


def _local_path(value):
    relative = Path(value)
    if relative.is_absolute() or relative.drive:
        raise Invalid(f"Store authorized data under a project-relative path: {value}")
    path = (protocol.ROOT / relative).resolve(strict=True)
    if not path.is_relative_to(protocol.ROOT):
        raise Invalid(f"Data path escapes the project: {value}")
    if any(part.startswith(".") for part in path.relative_to(protocol.ROOT).parts):
        raise Invalid(f"Data path cannot read hidden files or directories: {value}")
    if not path.is_file():
        raise Invalid(f"Data path is not a regular file: {value}")
    return path


def _headers(values):
    if not values or any(not isinstance(value, str) or not value.strip() for value in values):
        raise Invalid("Expected nonblank text column names")
    if len(set(values)) != len(values):
        raise Invalid("Duplicate input column name")
    return values


def _records(matrix):
    if not matrix:
        raise Invalid("Empty input table")
    header = _headers(matrix[0])
    rows = []
    for position, row in enumerate(matrix[1:], start=2):
        if len(row) != len(header):
            raise Invalid(f"Input row {position} has an incorrect field count")
        rows.append(dict(zip(header, row, strict=True)))
    return header, rows


def _unique_pairs(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise Invalid("Duplicate JSON key")
    return value


def _table(path, raw, sheet):
    suffix = path.suffix.lower()
    if sheet and suffix != ".xlsx":
        raise Invalid("sheet is only valid for .xlsx")
    if suffix == ".csv":
        with StringIO(raw.decode("utf-8-sig"), newline="") as file:
            return _records(list(csv.reader(file, strict=True)))
    if suffix == ".json":
        rows = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs, parse_float=Decimal)
        if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
            raise Invalid("JSON input must be a nonempty list of objects")
        header = _headers(list(rows[0]))
        if any(set(row) != set(header) for row in rows):
            raise Invalid("JSON input records must have consistent keys; use null for absent values")
        return header, rows
    if suffix == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as error:
            raise Invalid("Excel requires the project's locked openpyxl dependency") from error
        try:
            book = load_workbook(BytesIO(raw), read_only=True, data_only=False)
        except zipfile.BadZipFile as error:
            raise Invalid("Invalid Excel archive") from error
        try:
            if sheet is not None and sheet not in book.sheetnames:
                raise Invalid(f"Unknown worksheet: {sheet}")
            selected = book[sheet] if sheet else book.worksheets[0]
            rows = []
            for row in selected.iter_rows():
                if any(cell.data_type == "f" for cell in row):
                    raise Invalid("Excel formula present; supply a reviewed values-only data snapshot")
                rows.append([cell.value for cell in row])
            while rows and all(cell is None for cell in rows[-1]):
                rows.pop()
            return _records(rows)
        finally:
            book.close()
    raise Invalid(f"Unsupported data format: {suffix}")


def _decimal(value):
    if isinstance(value, bool):
        raise Invalid("Boolean is not a numeric observation")
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise Invalid(f"Invalid numeric value: {value!r}") from error
    if not number.is_finite() or not -100 <= number.adjusted() <= 100:
        raise Invalid("Numeric value must be finite and within supported Decimal range")
    return number


def _coerce(value, column, *, source_units):
    if column["type"] == "string":
        if not isinstance(value, str):
            raise Invalid("Expected text; review implicit conversion before use")
        value = value.strip()
        if not value:
            raise Invalid("Blank text cannot serve as an explicit fill value")
        return value
    number = _decimal(value)
    if source_units:
        factor = _decimal(column["factor"])
        with localcontext() as context:
            context.prec = max(42, len(number.as_tuple().digits) + len(factor.as_tuple().digits))
            number = _decimal(number * factor)
    if column["type"] == "integer":
        if number != number.to_integral_value():
            raise Invalid("Conversion would lose integer precision")
        return int(number)
    return number


def _plan_rules(table, header):
    columns = copy.deepcopy(table["columns"])
    names = [col["name"] for col in columns]
    if len(set(names)) != len(names) or not set(names) <= set(header) or not set(table["key"]) <= set(names):
        raise Invalid(f"{table['id']}: inspect selected columns and declared key")
    for col in columns:
        col.update(missing_count=0, imputed_count=0, outlier_count=0)
        if col["type"] == "string" and (col["factor"] != 1 or col["input_unit"] != col["unit"]
                                        or "min" in col or "max" in col):
            raise Invalid(f"{col['name']}: text cannot be scaled or bounded numerically")
        if col["input_unit"] == col["unit"] and col["factor"] != 1:
            raise Invalid(f"{col['name']}: equal units require factor 1")
        if "min" in col and "max" in col and _decimal(col["min"]) > _decimal(col["max"]):
            raise Invalid(f"{col['name']}: min exceeds max")
        if (col["missing"] == "fill") != ("fill" in col):
            raise Invalid(f"{col['name']}: fill value must accompany only the fill policy")
        if "fill" in col:
            _coerce(col["fill"], col, source_units=False)
    return columns


def _cell(raw_value, column):
    blank = raw_value is None or isinstance(raw_value, str) and not raw_value.strip()
    if blank:
        column["missing_count"] += 1
        policy = column["missing"]
        if policy == "error":
            raise Invalid("Missing value")
        if policy in {"keep", "drop"}:
            return None, policy == "drop"
        column["imputed_count"] += 1
        value = _coerce(column["fill"], column, source_units=False)
    else:
        value = _coerce(raw_value, column, source_units=True)
    low = "min" in column and value < _decimal(column["min"])
    high = "max" in column and value > _decimal(column["max"])
    if low or high:
        column["outlier_count"] += 1
        if column["outlier"] == "error":
            raise Invalid("Value outside configured target-unit range")
        return value, column["outlier"] == "drop"
    return value, False


def clean_table(table, header, rows):
    columns = _plan_rules(table, header)
    positions = {column["name"]: i for i, column in enumerate(columns)}
    seen = {}
    duplicate_count = 0
    rejected = 0
    records = []
    for position, row in enumerate(rows, start=1):
        cells = []
        drop = False
        for col in columns:
            try:
                value, reject = _cell(row[col["name"]], col)
            except Invalid as error:
                raise Invalid(f"{table['id']} record {position} column {col['name']}: {error}") from error
            cells.append(value)
            drop |= reject
        if drop:
            rejected += 1
            continue
        key = tuple(cells[positions[name]] for name in table["key"])
        record = tuple(cells)
        if None in key:
            raise Invalid(f"{table['id']} record {position}: missing key")
        if key not in seen:
            seen[key] = record
            records.append(record)
        elif table["duplicate_policy"] == "drop-identical" and seen[key] == record:
            duplicate_count += 1
        else:
            raise Invalid(f"{table['id']} record {position}: duplicate or conflicting key")
    stream = StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(positions)
    for row in records:
        writer.writerow(format(value, "f") if isinstance(value, Decimal) else value for value in row)
    return stream.getvalue(), {
        "rows_before": len(rows),
        "rows_after": len(records),
        "rejected_rows": rejected,
        "duplicates_removed": duplicate_count,
        "columns": columns,
    }


def _normalized_field(key, value):
    if key == "authors":
        return [_normalized_field("author", author) for author in value]
    if isinstance(value, str):
        return " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    return value


def _bib_value(value):
    replacements = {
        "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "%": r"\%", "&": r"\&",
        "_": r"\_", "#": r"\#", "$": r"\$", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}",
    }
    return "".join(replacements.get(char, char) for char in " ".join(str(value).split()))


def _citation(candidate, inputs):
    result = {key: val for key, val in candidate.items() if key != "snapshot"}
    result["claim_status"] = "manual_check_required" if result.get("uses") else "not_supplied"
    if "snapshot" not in candidate:
        result.update(verification="pending", details="No authoritative bibliographic metadata snapshot provided")
        return result, None
    snapshot, ref = read_json(_local_path(candidate["snapshot"]), "data-citation-snapshot")
    inputs[ref["path"]] = ref
    result.update(snapshot=ref, source_url=snapshot["source_url"], retrieved_at=snapshot["retrieved_at"])
    if "doi" not in candidate:
        result.update(verification="pending", details="Missing candidate DOI; confirm identity before citing")
        return result, None
    mismatch = [
        field for field in ("title", "authors", "year", "doi")
        if _normalized_field(field, candidate[field]) != _normalized_field(field, snapshot[field])
    ]
    if mismatch:
        result.update(verification="metadata_mismatch", details="Mismatch: " + ", ".join(mismatch))
        return result, None
    result.update(verification="metadata_matched", details="Fields match the supplied publisher metadata snapshot")
    fields = {
        "title": snapshot["title"], "author": " and ".join(snapshot["authors"]),
        "year": snapshot["year"], "doi": snapshot["doi"], "url": "https://doi.org/" + snapshot["doi"],
    }
    fields.update({key: snapshot[key] for key in ("journal", "volume", "issue", "pages") if key in snapshot})
    body = ",\n".join(f"  {key} = {{{_bib_value(value)}}}" for key, value in fields.items())
    entry_type = "article" if "journal" in fields else "misc"
    return result, f"@{entry_type}{{{candidate['id']},\n{body}\n}}\n"


def _md(value):
    return str(value).replace("|", r"\|").replace("\r\n", " ").replace("\n", " ")


def _dictionary(datasets):
    lines = ["# 数据字典", ""]
    for item in datasets:
        lines.extend([
            f"## {item['id']}", "",
            f"主键为 {', '.join(item['key'])}。清洗后文件为 {item['output']['path']}。", "",
            "| 字段 | 类型 | 输入单位 | 输出单位 | 倍率 | 缺失 | 填补 | 异常 |",
            "| --- | --- | --- | --- | ---: | ---: | ---: | ---: |",
        ])
        for col in item["columns"]:
            keys = ("name", "type", "input_unit", "unit", "factor", "missing_count", "imputed_count", "outlier_count")
            lines.append("| " + " | ".join(_md(col[k]) for k in keys) + " |")
        lines.extend(["", "缺失、填补和异常计数基于去重和整行剔除前的记录。", ""])
    return "\n".join(lines) + "\n"


def _ledger(sources, bibliography, searches):
    lines = ["# 来源与检索记录", "", "## 数据来源", ""]
    for source in sources:
        lines.append(
            f"- {source['id']}（{source['classification']}）。文件 {_md(source['path'])}。"
            f"  来源 {_md(source['origin'])}。许可或使用范围 {_md(source['license'])}。"
        )
        for key, label in (("evidence", "记录"), ("version", "版本"), ("retrieved_at", "取得日期")):
            if key in source:
                lines.append(f"  {label}为 {_md(source[key])}。")
    lines.extend(["", "## 检索任务", ""])
    for item in searches:
        lines.append(f"- {item['id']}（{item['status']}）。范围 {_md(item['scope'])}，查询 {_md(item['query'])}。{_md(item['notes'])}")
    lines.extend(["", "## 文献与引用对应", ""])
    for item in bibliography:
        lines.append(f"- {item['id']}（{item['verification']}）。{_md(item['title'])}。{_md(item['details'])}。")
        if "source_url" in item:
            lines.append(f"  快照来源 {_md(item['source_url'])}，取得日期 {item['retrieved_at']}。")
        for use in item.get("uses", ()):
            location = "，定位 " + _md(use["locator"]) if "locator" in use else ""
            lines.append(f"  - 待核验主张与原文对应关系。{_md(use['claim'])}{location}。")
    return "\n".join(lines) + "\n"


def _publish(output, files):
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.parent.resolve() != output.parent or output.resolve() != output:
        raise Invalid("Run directory cannot be redirected")
    if output.exists():
        raise Invalid(f"Use a fresh data run ID: {output.name}")
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".data-") as temp:
        stage = Path(temp) / "package"
        stage.mkdir()
        for relative, text in files.items():
            path = stage / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
        stage.rename(output)


REPLAY = """from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
root = here.parents[1]
if len(sys.argv) != 2:
    raise SystemExit("usage: clean_data.py NEW-RUN-ID")
from hashlib import sha256
import json

manifest = json.loads((here / "data_manifest.json").read_text(encoding="utf-8"))
for ref in [*manifest["inputs"][1:], *[x for x in manifest["artifacts"] if x["path"].endswith("/data_plan.json")]]:
    path = root / ref["path"]
    if not path.resolve().is_relative_to(root) or sha256(path.read_bytes()).hexdigest() != ref["sha256"]:
        raise SystemExit(f"Input hash mismatch: {ref['path']}")
raise SystemExit(subprocess.call(
    [sys.executable, str(root / "tools" / "mcm.py"), "data", "--plan", str(here / "data_plan.json"),
     "--run-id", sys.argv[1]], cwd=root,
))
"""


def run(args):
    protocol.check_run_id(args.run_id)
    plan, ref = read_json(args.plan, "data-plan")
    inputs = {ref["path"]: ref}
    output = protocol.RUNS / args.run_id
    sources = {source["id"]: source for source in plan["sources"]}
    require_unique(plan["sources"], "source")
    require_unique(plan["datasets"], "dataset")
    require_unique(plan.get("bibliography", []), "reference")
    require_unique(plan.get("searches", []), "search")
    files = {}
    source_inputs = {}
    datasets = []
    unresolved = []
    for source in sources.values():
        if source["classification"] in {"proxy", "estimated"} and "evidence" not in source:
            raise Invalid(f"{source['id']}: explain the estimation or substitution basis")
        path = _local_path(source["path"])
        raw = path.read_bytes()
        origin = _reference(path, raw)
        inputs[origin["path"]] = origin
        source_inputs[source["id"]] = (path, raw, origin)
    for table in plan["datasets"]:
        if table["source_id"] not in source_inputs:
            raise Invalid(f"{table['id']}: unknown source {table['source_id']}")
        path, raw, origin = source_inputs[table["source_id"]]
        try:
            header, rows = _table(path, raw, table.get("sheet"))
        except (csv.Error, InvalidOperation) as error:
            raise Invalid(f"{table['id']}: invalid input data: {error}") from error
        text, stats = clean_table(table, header, rows)
        relative = f"cleaned_data/{table['id']}.csv"
        files[relative] = text
        datasets.append({**table, **stats, "input": origin, "output": _reference(output / relative, text.encode("utf-8"))})
        if any(col["missing"] == "keep" and col["missing_count"] or
               col["outlier"] == "keep" and col["outlier_count"] for col in stats["columns"]):
            unresolved.append(f"{table['id']}: review observations marked keep")
    bibliography = []
    entries = []
    for candidate in plan.get("bibliography", []):
        result, entry = _citation(candidate, inputs)
        bibliography.append(result)
        if entry is not None:
            entries.append(entry)
        else:
            unresolved.append(f"{result['id']}: {result['verification']}")
        if result["claim_status"] == "manual_check_required":
            unresolved.append(f"{result['id']}: citation claim requires checking original text")
    searches = plan.get("searches", [])
    unresolved.extend(f"{item['id']}: search {item['status']}" for item in searches if item["status"] != "completed")
    try:
        excel_version = version("openpyxl")
    except PackageNotFoundError:
        excel_version = "not installed"
    logs = [f"mode=offline; openpyxl={excel_version}; cleaner_sha256={sha256(Path(__file__).read_bytes()).hexdigest()}"]
    logs.extend(
        f"{item['id']}: {item['rows_before']} input, {item['rows_after']} output, "
        f"{item['rejected_rows']} rejected, {item['duplicates_removed']} duplicates removed"
        for item in datasets
    )
    logs.extend(f"pending: {item}" for item in unresolved)
    files.update({
        "data_dictionary.md": _dictionary(datasets), "sources.md": _ledger(plan["sources"], bibliography, searches),
        "references.bib": "\n".join(entries) if entries else "% No metadata-matched citations\n",
        "data_plan.json": _json(plan), "clean_data.py": REPLAY,
        "data.log": "\n".join(logs) + "\n",
    })
    manifest = envelope(args.run_id, plan["case_id"], "partial" if unresolved else "ok", inputs.values(), unresolved)
    manifest.update(sources=plan["sources"], datasets=datasets, bibliography=bibliography, searches=searches,
                    artifacts=[_reference(output / path, text.encode("utf-8")) for path, text in sorted(files.items())])
    validate("data-manifest", manifest)
    files["data_manifest.json"] = _json(manifest)
    _publish(output, files)
    print(output)
    return 0
