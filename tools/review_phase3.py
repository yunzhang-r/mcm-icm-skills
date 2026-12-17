"""Audit data and experiment bundles from their recorded evidence."""

from collections import Counter, defaultdict
from copy import deepcopy
import csv
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO, StringIO
import json
import math
from pathlib import Path
import random
import re
from statistics import fmean, pvariance, stdev
from unicodedata import normalize
from urllib.parse import urlsplit

from model import validate_instance
from protocol import Invalid, ROOT, envelope, read_json, validate, write_run
from review import Audit, _check_result


MISSING = object()
REPO_INPUT_DIRS = ("data", "evals", "materials", "runs", "tools")
REDACTED_DIRS = {".git", ".venv", ".ssh", ".aws", ".codex", ".agents"}
REDACTED_FILES = {"auth.json", "credentials.json", "credentials", "id_rsa", "id_ed25519"}


class Evidence:
    """Open only the submitted manifest bundle and permitted evidence roots."""

    def __init__(self, manifest, source_roots, first_ref, audit):
        self.bundle = manifest.resolve().parent
        self.roots = [self.bundle, *(ROOT / name for name in REPO_INPUT_DIRS)]
        self.roots.extend(path.resolve() for path in source_roots)
        self.refs = {first_ref["path"]: first_ref}
        self.current = {}
        self.audit = audit

    def resolve(self, name):
        if not isinstance(name, str) or not name:
            raise Invalid("引用路径缺失")
        path = Path(name)
        return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()

    def get(self, ref, location, *, local=False):
        if not isinstance(ref, dict) or not re.fullmatch(r"[0-9a-f]{64}", str(ref.get("sha256", ""))):
            self.audit.issue(location, "缺少 SHA-256 制品引用。", "提供带路径及 SHA-256 的原始制品引用。")
            return None
        try:
            path = self.resolve(ref.get("path"))
        except (ValueError, OSError) as error:
            self.audit.issue(location, f"制品路径无效：{error}。", "提供正确的文件位置。")
            return None
        roots = [self.bundle] if local else self.roots
        if any(part.casefold() in REDACTED_DIRS for part in path.parts) or (
            path.name.casefold() in REDACTED_FILES or path.name.lower().startswith(".env")
            or path.suffix.lower() in {".pem", ".key", ".pfx"}
        ):
            self.audit.issue(location, "制品引用指向保留配置或凭据位置。", "提供专用数据或运行制品。")
            return None
        if not any(path.is_relative_to(root) for root in roots):
            if local:
                self.audit.issue(location, "输出制品指向清单目录之外。", "提交同一批次的本地输出制品。")
            else:
                self.audit.uncertain(location, "原始文件在当前证据范围之外。", "显式提供 --source-root 或本地快照。")
            return None
        try:
            if path not in self.current:
                raw = path.read_bytes()
                self.current[path] = (raw, sha256(raw).hexdigest())
            raw, digest = self.current[path]
        except OSError:
            self.audit.issue(location, "引用的本地文件不可读取或不存在。", "提交可读的原始制品。")
            return None
        label = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        self.refs[label.as_posix()] = {"path": label.as_posix(), "sha256": digest}
        if digest != ref["sha256"]:
            self.audit.issue(location, "制品 SHA-256 与记录不一致。", "恢复原始版本或重新生成完整批次。")
            return None
        return path, raw

    def get_trial_backend(self, name, trial_path, location):
        """Read an unpinned backend record only beside its pinned trial wrapper."""
        path = self.resolve(name)
        if not path.is_relative_to(trial_path.parent) or path.name not in {"solve_result.json", "stdout.txt"}:
            self.audit.issue(location, "后端输出路径与逐次运行不对应。", "提交同一试验目录的求解器记录。")
            return None
        try:
            content = path.read_bytes()
        except OSError:
            self.audit.issue(location, "原始后端输出缺失。", "保留求解器输出与退出状态。")
            return None
        label = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        self.refs[label.as_posix()] = {"path": label.as_posix(), "sha256": sha256(content).hexdigest()}
        return _json((path, content))


def _json(snapshot):
    return json.loads(snapshot[1].decode("utf-8-sig"))


def _number(value):
    if isinstance(value, bool) or value is None:
        raise ValueError("应为有限数字")
    try:
        answer = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("应为有限数字") from error
    if not answer.is_finite():
        raise ValueError("应为有限数字")
    return answer


def _same_number(left, right):
    if left is None or right is None:
        return left is None and right is None
    left, right = _number(left), _number(right)
    return abs(left - right) <= Decimal("1e-8") * max(Decimal(1), abs(left), abs(right))


def _csv(raw):
    reader = csv.DictReader(StringIO(raw.decode("utf-8-sig"), newline=""))
    fields = reader.fieldnames or []
    if not fields or len(set(fields)) != len(fields) or any(not x for x in fields):
        raise Invalid("CSV 缺少唯一列名")
    rows = list(reader)
    if any(None in row or None in row.values() for row in rows):
        raise Invalid("CSV 数据行与表头宽度不一致")
    return fields, rows


def _public_uri(url):
    try:
        parts = urlsplit(url)
        return parts.scheme in {"http", "https"} and bool(parts.hostname) and not parts.username
    except ValueError:
        return False


def _raw_table(snapshot, table):
    path, content = snapshot
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return _csv(content)
    if suffix == ".json":
        rows = _json(snapshot)
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise Invalid("JSON 原始数据应为对象数组")
        return {key for row in rows for key in row}, rows
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(BytesIO(content), read_only=True, data_only=True)
        try:
            sheet = book[table["sheet"]] if table.get("sheet") else book[book.sheetnames[0]]
            values = iter(sheet.values)
            fields = list(next(values, ()))
            if not fields or len(set(fields)) != len(fields) or any(not isinstance(k, str) or not k for k in fields):
                raise Invalid("Excel 缺少唯一文本列名")
            return fields, [dict(zip(fields, row, strict=True)) for row in values]
        finally:
            book.close()
    raise Invalid(f"无法独立核查此原始数据格式：{suffix}")


UNIT_SCALE = {
    "mg": ("mass", Decimal("0.000001")), "g": ("mass", Decimal("0.001")),
    "kg": ("mass", Decimal(1)), "t": ("mass", Decimal(1000)),
    "mm": ("length", Decimal("0.001")), "cm": ("length", Decimal("0.01")),
    "m": ("length", Decimal(1)), "km": ("length", Decimal(1000)),
    "ms": ("time", Decimal("0.001")), "s": ("time", Decimal(1)),
    "min": ("time", Decimal(60)), "h": ("time", Decimal(3600)),
    "mL": ("volume", Decimal("0.001")), "L": ("volume", Decimal(1)),
    "%": ("fraction", Decimal("0.01")), "ratio": ("fraction", Decimal(1)),
}
PREFIX_SCALE = {"milli_": Decimal("0.001"), "centi_": Decimal("0.01"), "kilo_": Decimal(1000)}


def _unit_definition(unit):
    if unit in UNIT_SCALE:
        return UNIT_SCALE[unit]
    for prefix, factor in PREFIX_SCALE.items():
        if unit.startswith(prefix):
            return unit.removeprefix(prefix), factor
    return unit, Decimal(1)


def _check_unit(column, audit, location):
    source = column["input_unit"]
    target = column["unit"]
    factor = _number(column.get("factor", 1))
    if not source.strip() or not target.strip() or factor <= 0:
        audit.issue(location, "单位名称为空，或换算系数非正。", "记录原单位、目标单位及正换算系数。")
        return
    if source == target:
        if factor != 1:
            audit.issue(location, "相同单位对应的换算系数不为 1。", "修正倍率或说明不同的单位名称。")
        return
    old, new = _unit_definition(source), _unit_definition(target)
    comparable = old[0] == new[0] or (source in UNIT_SCALE and target in UNIT_SCALE)
    if comparable:
        if old[0] != new[0] or not _same_number(factor * new[1], old[1]):
            audit.issue(location, f"量纲或系数与 {source} 到 {target} 的换算不符。", "按正式单位定义重定换算系数。")
    else:
        audit.uncertain(location, f"{source} 到 {target} 的定义需原始数据字典核实。", "附供应商字典或外部单位定义。")


def _clean_value(raw, column, counters):
    value = raw.strip() if isinstance(raw, str) else raw
    missing = value is None or value == ""
    field = column["name"]
    if missing:
        counters[field]["missing_count"] += 1
        policy = column["missing"]
        if policy == "drop":
            return MISSING, True
        if policy == "keep":
            return MISSING, False
        if policy != "fill":
            raise Invalid(f"{field} 的缺失值与错误策略冲突")
        value = column["fill"]
        counters[field]["imputed_count"] += 1
    if column["type"] == "string":
        if not isinstance(value, str) or not value.strip():
            raise Invalid(f"{field} 应为非空文本")
        return value.strip(), False
    value = _number(value) * (1 if missing else _number(column.get("factor", 1)))
    if column["type"] == "integer" and value != value.to_integral_value():
        raise Invalid(f"{field} 换算后并非整数")
    below = "min" in column and value < _number(column["min"])
    above = "max" in column and value > _number(column["max"])
    if below or above:
        counters[field]["outlier_count"] += 1
        flag = column["outlier"]
        if flag == "error":
            raise Invalid(f"{field} 存在超出允许范围的数值")
        return value, flag == "drop"
    return value, False


def _recheck_table(raw_snapshot, output_snapshot, table, audit, location):
    fields, raw_rows = _raw_table(raw_snapshot, table)
    headers, cleaned = _csv(output_snapshot[1])
    columns = table["columns"]
    names = [item["name"] for item in columns]
    counters = defaultdict(Counter)
    if names != headers or len(set(names)) != len(names) or (raw_rows and not set(names) <= set(fields)):
        audit.issue(location + ".columns", "原始文件、配置列和输出列不能对应。", "核对列投影和输出表头。")
        return
    keys = [names.index(key) for key in table["key"]]
    seen = {}
    expected = []
    dropped = duplicate = 0
    for row in raw_rows:
        transformed = [_clean_value(row.get(item["name"]), item, counters) for item in columns]
        if any(remove for _, remove in transformed):
            dropped += 1
            continue
        normalized = tuple(value for value, _ in transformed)
        key = tuple(normalized[index] for index in keys)
        if MISSING in key:
            raise Invalid(f"{location} 清洗后存在缺失主键")
        if key in seen:
            if table["duplicate_policy"] != "drop-identical" or seen[key] != normalized:
                raise Invalid(f"{location} 含冲突或不允许删除的重复主键")
            duplicate += 1
            continue
        seen[key] = normalized
        expected.append(normalized)
    counts = dict(rows_before=len(raw_rows), rows_after=len(expected), rejected_rows=dropped, duplicates_removed=duplicate)
    for key, count in counts.items():
        if count != table[key]:
            audit.issue(f"{location}.{key}", f"从原始记录重算为 {count}，记录为 {table[key]}。", "重算清洗统计。")
    for column in columns:
        for key in ("missing_count", "imputed_count", "outlier_count"):
            field = column["name"]
            if column[key] != counters[field][key]:
                audit.issue(f"{location}.{field}.{key}", "列计数与原始记录复算不符。", "修正列级清洗统计。")
    if len(cleaned) != len(expected):
        audit.issue(location + ".output", f"实际输出有 {len(cleaned)} 行，应有 {len(expected)} 行。", "重生成输出并核对行级规则。")
    for row_number, (row, target) in enumerate(zip(cleaned, expected), 2):
        for column, expected_value in zip(columns, target, strict=True):
            field = column["name"]
            observed = row[field]
            try:
                matches = observed == "" if expected_value is MISSING else (
                    observed == expected_value if column["type"] == "string" else _same_number(observed, expected_value)
                )
            except ValueError:
                matches = False
            if not matches:
                audit.issue(f"{location}.output.row{row_number}.{field}", "值与按原始文件重算的清洗结果不符。", "检查填补、单位换算或异常规则。")
                return counts
    return counts


def _index(records, key):
    indexed = {record[key]: record for record in records}
    if len(indexed) != len(records):
        raise Invalid(f"{key} 记录重复")
    return indexed


def _review_data(manifest, audit, evidence):
    plan_snapshot = evidence.get(manifest["inputs"][0], "data.plan")
    plan = _json(plan_snapshot) if plan_snapshot else None
    if plan:
        validate("data-plan", plan)
        if manifest["case_id"] != plan["case_id"]:
            audit.issue("data.plan", "数据清单和清洗计划 case_id 不一致。", "提供同一案例的计划。")
    sources = _index(manifest["sources"], "id")
    planned_sources = _index(plan["sources"], "id") if plan else {}
    planned_tables = _index(plan["datasets"], "id") if plan else {}
    for source_id, source in sources.items():
        where = f"source.{source_id}"
        planned = planned_sources.get(source_id, {})
        if plan and (not planned or any(source.get(k) != v for k, v in planned.items())):
            audit.issue(where, "来源分类、路径或许可与计划不一致。", "保留可追溯的来源身份和授权信息。")
        if not all(source[field].strip() for field in ("origin", "license")):
            audit.issue(where, "来源和许可需有有效记录。", "提供发布者、版本及许可；未确认时记录为待核。")
        origin = source["origin"]
        if origin.startswith(("http:", "https:")) and not _public_uri(origin):
            audit.issue(where, "公共来源 URI 格式无效。", "提供可核对的权威来源或 DOI 页面。")
        if source["classification"] != "synthetic":
            audit.uncertain(where, "来源真实性或外部授权尚未在本地独立核定。", "请按原站、版本和许可确认原始数据，保留快照。")
    if plan and set(sources) != set(planned_sources):
        audit.issue("data.sources", "来源清单与清洗计划不完整对应。", "补齐或移除偏离计划的来源。")
    tables = _index(manifest["datasets"], "id")
    if plan and set(tables) != set(planned_tables):
        audit.issue("data.datasets", "数据集与清洗计划不完整对应。", "核对本次生成的数据集列表。")
    audit.checks["datasets"] = {}
    for table_id, table in tables.items():
        where = f"datasets.{table_id}"
        source = sources.get(table["source_id"])
        if not source:
            audit.issue(where + ".source_id", "数据引用的来源未登记。", "给数据集绑定真实来源记录。")
        elif evidence.resolve(source["path"]) != evidence.resolve(table["input"]["path"]):
            audit.issue(where + ".source_id", "原始文件与来源记录的路径不一致。", "修复来源与输入映射。")
        planned = planned_tables.get(table_id, {})
        if planned:
            plan_cols = _index(planned["columns"], "name")
            actual_cols = _index(table["columns"], "name")
            if (list(plan_cols) != list(actual_cols) or any(
                any(actual_cols.get(key, {}).get(k) != v for k, v in item.items()) for key, item in plan_cols.items()
            ) or any(planned.get(key) != table.get(key) for key in ("source_id", "key", "sheet", "duplicate_policy"))):
                audit.issue(where + ".plan", "清洗列、单位或策略与原计划不一致。", "审阅变更后重新生成，不覆盖原计划。")
        for column in table["columns"]:
            _check_unit(column, audit, f"{where}.{column['name']}.unit")
        if table["input"] not in manifest["inputs"]:
            audit.issue(where + ".input", "原始数据缺少清单输入指纹。", "记录原始数据的输入引用。")
        raw = evidence.get(table["input"], where + ".input")
        output = evidence.get(table["output"], where + ".output", local=True)
        if raw and output:
            try:
                summary = _recheck_table(raw, output, table, audit, where)
            except (Invalid, ValueError, TypeError, KeyError, ImportError) as error:
                audit.issue(where, f"未能按原始数据复核清洗：{error}。", "补齐格式、依赖或清洗证据。")
            else:
                if summary is not None:
                    audit.checks["datasets"][table_id] = summary
    _check_citations(manifest, plan, audit, evidence)
    for artifact in manifest["artifacts"]:
        evidence.get(artifact, "data.artifacts", local=True)


def _check_citations(manifest, plan, audit, evidence):
    citations = _index(manifest["bibliography"], "id")
    planned = _index(plan.get("bibliography", []), "id") if plan else {}
    if plan and set(citations) != set(planned):
        audit.issue("bibliography", "文献记录与计划中的引用键不一致。", "补齐一对一的书目来源。")

    def tidy(value):
        return " ".join(normalize("NFKC", value).casefold().split())

    for key, entry in citations.items():
        where = f"bibliography.{key}"
        initial = planned.get(key, {})
        if initial and any(entry.get(k) != value for k, value in initial.items() if k != "snapshot"):
            audit.issue(where, "书目信息或正文定位偏离原计划。", "保留计划中的作者、年份、题名、DOI 与使用位置。")
        ref = entry.get("snapshot")
        if not ref:
            if entry["verification"] != "pending":
                audit.issue(where, "声称校验过书目但未提交元数据快照。", "提供快照证据。")
            else:
                audit.uncertain(where, "元数据尚待核验。", "附权威元数据快照。")
            continue
        if initial.get("snapshot") and evidence.resolve(initial["snapshot"]) != evidence.resolve(ref["path"]):
            audit.issue(where, "元数据快照路径与计划不一致。", "提供实际指定的书目快照。")
        if ref not in manifest["inputs"]:
            audit.issue(where, "元数据快照缺少输入指纹。", "补录可检查的 SHA-256。")
        snap = evidence.get(ref, where + ".snapshot")
        if not snap:
            continue
        original = _json(snap)
        validate("data-citation-snapshot", original)
        matches = (tidy(entry["title"]) == tidy(original["title"])
                   and list(map(tidy, entry["authors"])) == list(map(tidy, original["authors"]))
                   and entry["year"] == original["year"]
                   and tidy(entry.get("doi", "")) == tidy(original["doi"])
                   and _public_uri(original["source_url"]))
        if not entry.get("doi") and entry["verification"] == "pending":
            audit.uncertain(where, "引用尚缺 DOI。", "核对出版方记录并确认文献身份。")
        elif not matches or entry["verification"] != "metadata_matched":
            audit.issue(where, "题名、作者、年份、DOI 或核验状态与快照证据不一致。", "修正引用并保留原始快照。")
        if entry.get("uses"):
            audit.uncertain(where + ".uses", "书目一致性无法证明引文支持正文论断。", "用原文页码或数据表逐项核对论断。")
    if any(entry["status"] != "completed" for entry in manifest["searches"]):
        audit.uncertain("data.searches", "存在未完成的公开来源检索。", "保留未完成状态并补齐检索证据。")


METRICS_HEADINGS = (
    "scenario_id", "method", "repetition", "seed", "status", "objective", "duration_seconds",
    "returncode", "instance_sha256", "result_path",
)


def _find_input(manifest, name, evidence, where):
    path = evidence.resolve(name)
    ref = next((item for item in manifest["inputs"] if evidence.resolve(item["path"]) == path), None)
    if ref is None:
        evidence.audit.issue(where, "原件未列入清单输入指纹。", "加入确定版本的输入引用。")
        return None
    return evidence.get(ref, where)


def _path_point(instance, name):
    if not name.startswith("/data/") or "~" in name:
        raise Invalid(f"参数点位置不在允许的数据字段中：{name}")
    parts = name.lstrip("/").split("/")
    current = instance
    for segment in parts[:-1]:
        current = current[int(segment)] if isinstance(current, list) else current[segment]
    return current, int(parts[-1]) if isinstance(current, list) else parts[-1]


def _materialization(instance, scenario, seed):
    """Rebuild changed and untouched fields without calling the experiment producer."""
    expected = deepcopy(instance)
    random_source = random.Random(seed)
    changes = []
    for patch in scenario["changes"]:
        parent, key = _path_point(expected, patch["path"])
        before = parent[key]
        if type(before) not in {int, float}:
            raise Invalid(f"目标为非数值字段：{patch['path']}")
        op, value = patch["op"], patch["value"]
        if op == "uniform":
            after = random_source.randint(*value)
        elif op == "scale":
            after = before * value
        elif op == "add":
            after = before + value
        else:
            after = value
        if instance["kind"] != "linear-program":
            after = round(after)
        _number(after)
        parent[key] = after
        changes.append({"path": patch["path"], "before": before, "after": after})
    return expected, changes


def _config_review(plan, audit):
    for scenario in plan["scenarios"]:
        loc = f"experiment.plan.{scenario['id']}"
        kind, changes = scenario["kind"], scenario["changes"]
        if not scenario["reason"].strip():
            audit.issue(loc, "场景缺少参数变化依据。", "给出扰动量级和实际含义。")
        if (kind == "base" and changes) or (kind == "ofat" and len(changes) != 1):
            audit.issue(loc, "基准或单因素设计不满足变量控制。", "保持基准不变，单因素中只变一个量。")
        if len({change["path"] for change in changes}) != len(changes):
            audit.issue(loc, "同一场景重复改变同一参数。", "合并为一个清楚的变化量。")
        for change in changes:
            if change["op"] == "uniform":
                lower, upper = change["value"]
                if lower > upper or kind != "monte-carlo":
                    audit.issue(loc, "均匀扰动范围倒置或用于非随机场景。", "明确随机实验与上下界。")


def _scenario_review(manifest, plan, base, audit, evidence):
    scenarios = _index(plan["scenarios"], "id")
    count = plan["repetitions"]
    recorded = {}
    for row in manifest["scenarios"]:
        key = row["scenario_id"], row["repetition"]
        loc = f"experiment.scenarios.{key[0]}.{key[1]}"
        if key in recorded:
            audit.issue(loc, "场景与重复号发生重复。", "保留每次独立运行记录。")
            continue
        seed = plan["base_seed"] + key[1] - 1
        if key[0] not in scenarios or not 1 <= key[1] <= count or row["seed"] != seed:
            audit.issue(loc, "场景、重复号或种子与计划不一致。", "按固定种子规则重做运行清单。")
        snap = evidence.get(row["instance"], loc + ".instance", local=True)
        actual = _json(snap) if snap else None
        if actual and base is not None and key[0] in scenarios:
            try:
                expected, changes = _materialization(base, scenarios[key[0]], seed)
            except (Invalid, KeyError, ValueError, TypeError, IndexError) as error:
                if not row["input_error"]:
                    audit.issue(loc, f"无法按计划重建场景：{error}。", "更正参数位置或将场景记为输入错误。")
            else:
                if actual != expected or changes != row["changes"]:
                    audit.issue(loc, "参数变更、种子重建结果或未扰动字段不一致。", "保留原实例，仅按已记录的变化生成场景。")
                try:
                    validate_instance(expected)
                except Invalid:
                    if not row["input_error"]:
                        audit.issue(loc, "扰动后的实例不满足模型协议。", "记录实际输入错误。")
                else:
                    if row["input_error"]:
                        audit.issue(loc, "合规实例被记录为输入错误。", "提供真实失败证据或重跑。")
        recorded[key] = (row, actual)
    expected = {(name, rep) for name in scenarios for rep in range(1, count + 1)}
    if expected != set(recorded):
        audit.issue("experiment.scenarios", "出现缺失或多余的场景重复记录。", "保留包括失败在内的完整试验矩阵。")
    return recorded


def _metric_row(row):
    return {
        "scenario_id": row["scenario_id"], "method": row["method"], "repetition": int(row["repetition"]),
        "seed": int(row["seed"]), "outcome": row["status"], "objective": row["objective"] or None,
        "duration_seconds": row["duration_seconds"], "returncode": int(row["returncode"]) if row["returncode"] else None,
        "instance_sha256": row["instance_sha256"],
    }


def _math_review(instance, raw, backend, audit, loc):
    if not instance or raw["outcome"] in {"input_error", "tool_unavailable", "solver_error"}:
        return
    if raw["solution"] is None and raw["outcome"] not in {"infeasible", "unbounded"}:
        if raw["objective"] is not None:
            audit.issue(loc, "原始记录有候选目标却没有解。", "提交实际解向量以复算数值。")
        return
    sub = Audit()
    details = {"best_bound": None, "relative_gap": None, "certificate": None}
    for name in details:
        if backend and name in backend:
            details[name] = backend[name]
    _check_result(sub, instance, {**details, **raw})
    for issue in sub.issues:
        if issue["severity"] in {"major", "critical"} or raw["outcome"] in {"optimal", "infeasible", "unbounded"}:
            audit.issue(loc + "." + issue["location"], issue["evidence"], issue["recommendation"], issue["severity"])


def _trial_review(metrics, manifested, plan, scenarios, audit, evidence):
    methods = _index(plan["methods"], "id")
    fields, rows = metrics
    if tuple(fields) != METRICS_HEADINGS:
        raise Invalid("指标列与运行协议不一致")
    observed = {}
    refs = _index(manifested, "path")
    used = set()
    for row in rows:
        item = _metric_row(row)
        key = item["scenario_id"], item["repetition"], item["method"]
        loc = f"experiment.metrics.{key[0]}.{key[1]}.{key[2]}"
        if key in observed or key[:2] not in scenarios or key[2] not in methods:
            audit.issue(loc, "运行键重复或超出计划中的场景或方法。", "核对批量运行矩阵。")
            continue
        scenario, instance = scenarios[key[:2]]
        if item["instance_sha256"] != scenario["instance"]["sha256"] or item["seed"] != scenario["seed"]:
            audit.issue(loc + ".pair", "同组方法使用的实例或种子不一致。", "用相同实例和种子复现成对比较。")
        if scenario["input_error"] and item["outcome"] != "input_error":
            audit.issue(loc, "输入错误场景仍声称有有效结果。", "保留输入失败状态。")
        path = row["result_path"]
        snap = evidence.get(refs.get(path), loc + ".result", local=True)
        if snap:
            if path in used:
                audit.issue(loc, "多个运行引用了同一原始试验。", "保持独立运行和制品的一对一映射。")
            used.add(path)
            raw = _json(snap)
            validate("experiment-trial", raw)
            numeric = ("objective", "duration_seconds")
            if (any(not _same_number(item[k], raw[k]) for k in numeric)
                    or any(raw[k] != value for k, value in item.items() if k not in numeric)):
                audit.issue(loc, "汇总指标、状态或运行信息与原始逐次试验不一致。", "从原始求解器结果重算 CSV。")
            backend = evidence.get_trial_backend(raw["backend_path"], snap[0], loc + ".backend") if raw["backend_path"] else None
            if backend and raw["outcome"] not in {"timeout", "solver_error", "tool_unavailable"} and any(
                raw[k] != backend.get(k) for k in ("outcome", "objective", "solution")
            ):
                audit.issue(loc + ".backend", "逐次试验与原始后端输出不一致。", "使用保存的原始求解器输出重建逐次记录。")
            _math_review(instance, raw, backend, audit, loc)
        observed[key] = item
    if used != set(refs):
        audit.issue("experiment.results", "逐次原始结果与汇总指标未一对一对应。", "补齐匹配的原始制品。")
    expected = {(*key, method) for key in scenarios for method in methods}
    if expected != set(observed):
        audit.issue("experiment.metrics", "指标缺失或多出运行项。", "保留每个场景、重复和方法的状态。")
    return observed


def _mean(values):
    return sum(values) / len(values) if values else None


def _claims_review(manifest, plan, recorded, audit, base):
    aggregated = defaultdict(list)
    for (scenario, _rep, method), item in recorded.items():
        aggregated[(scenario, method, item["outcome"])].append(item["objective"])
    claims = manifest["claims"]
    lookup = {(row["scenario_id"], row["method"], row["status"]): row for row in claims}
    if len(lookup) != len(claims) or set(lookup) != set(aggregated):
        audit.issue("experiment.claims", "汇总结论中的状态分组与逐次指标不一致。", "保留每种状态并从原始数据重汇总。")
    for key, values in aggregated.items():
        if key not in lookup:
            continue
        listed = lookup[key]
        computed = _mean([_number(value) for value in values if value is not None])
        if len(values) != listed["count"] or not _same_number(computed, listed["mean_objective"]):
            audit.issue("experiment.claims." + "/".join(key), "次数或平均目标不能由逐次结果重现。", "按相同状态与有效目标口径重算。")
    audit.checks["status_counts"] = {"/".join(key): len(values) for key, values in aggregated.items()}
    if base:
        _paired_comparisons(manifest["comparisons"], plan, recorded, base["data"].get("sense") == "max", audit)


def _paired_comparisons(comparisons, plan, recorded, maximize, audit):
    refs = [entry["id"] for entry in plan["methods"] if entry["kind"] == "baseline"] or [plan["methods"][0]["id"]]
    candidates = [entry["id"] for entry in plan["methods"] if entry["id"] not in refs]
    expected = {(scenario["id"], left, right) for scenario in plan["scenarios"] for left in refs for right in candidates}
    found = {(row["scenario_id"], row["reference_method"], row["candidate_method"]): row
             for row in comparisons}
    if len(found) != len(comparisons) or set(found) != expected:
        audit.issue("experiment.comparisons", "存在缺失、重复或不应比较的方法组合。", "按计划成对列出基线和候选。")
    repeats = plan["repetitions"]
    for (scenario, left, right), row in found.items():
        deltas = []
        for rep in range(1, repeats + 1):
            old = recorded.get((scenario, rep, left), {}).get("objective")
            new = recorded.get((scenario, rep, right), {}).get("objective")
            if old is not None and new is not None:
                step = _number(new) - _number(old)
                deltas.append(step if maximize else -step)
        if (row["paired_attempts"] != repeats or row["matched_pairs"] != len(deltas)
                or not _same_number(_mean(deltas), row["mean_improvement"])):
            audit.issue(f"experiment.comparisons.{scenario}.{left}.{right}", "配对数、有效样本数或改进方向与实际目标不符。", "用双方均有有效目标的同组重复重算。")


def _check_report_claims(manifest, report, audit):
    summary_lines = set()
    for item in manifest["claims"]:
        summary_lines.add((f"- {item['scenario_id']}／{item['method']}，状态 {item['status']}，"
                           f"次数 {item['count']}，有记录的平均目标为 {item['mean_objective']}。"))
    for item in manifest["comparisons"]:
        summary_lines.add((f"- {item['scenario_id']}，{item['candidate_method']} 对 {item['reference_method']}，"
                           f"配对 {item['matched_pairs']}／{item['paired_attempts']}，平均改进为 {item['mean_improvement']}。"))
    bullets = [line for line in report.splitlines() if line.startswith("- ")]
    if len(bullets) != len(summary_lines) or set(bullets) != summary_lines:
        audit.issue("experiment.report", "报告中的定量条目与机器可读结论不一致。", "从原始结果重算结构化指标，再更新报告。")


def _review_experiment(manifest, audit, evidence):
    original_plan = evidence.get(manifest["inputs"][0], "experiment.original_plan")
    plan_snap = evidence.get(manifest["plan"], "experiment.plan", local=True)
    metric_snap = evidence.get(manifest["metrics"], "experiment.metrics", local=True)
    if not plan_snap or not metric_snap:
        return
    plan = _json(plan_snap)
    validate("experiment-plan", plan)
    if ((original_plan and _json(original_plan) != plan) or manifest["case_id"] != plan["case_id"]
            or manifest["methods"] != plan["methods"]):
        audit.issue("experiment.plan", "案例、计划或比较方法与提交计划不一致。", "使用与本次实验一致的固定计划。")
    _config_review(plan, audit)
    raw = _find_input(manifest, plan["instance"], evidence, "experiment.base_instance")
    base = _json(raw) if raw else None
    scenarios = _scenario_review(manifest, plan, base, audit, evidence)
    recorded = _trial_review(_csv(metric_snap[1]), manifest["results"], plan, scenarios, audit, evidence)
    _claims_review(manifest, plan, recorded, audit, base)
    saw_report = False
    for artifact in manifest["outputs"]:
        snap = evidence.get(artifact, "experiment.outputs", local=True)
        if snap and snap[0].name == "experiment_report.md":
            saw_report = True
            _check_report_claims(manifest, snap[1].decode("utf-8-sig"), audit)
    if not saw_report:
        audit.issue("experiment.report", "缺少可核对的实验报告。", "提交本次批量运行产出的报告。")
    audit.checks["scenarios"] = len(scenarios)
    audit.checks["trials"] = len(recorded)


def _morris_indices(matrix, values, names, bounds, levels):
    delta = levels / (2 * (levels - 1))
    effects = [[] for _ in names]
    width = len(names) + 1
    for first in range(0, len(matrix), width):
        used = set()
        for step in range(first, first + width - 1):
            change = [i for i, (a, b) in enumerate(zip(matrix[step], matrix[step + 1], strict=True)) if a != b]
            if len(change) != 1 or change[0] in used:
                raise Invalid("Morris 轨迹每一步应改变一个尚未扫描的因素")
            i = change[0]
            used.add(i)
            low, high = bounds[i]
            normalized_step = (matrix[step + 1][i] - matrix[step][i]) / (high - low)
            if not math.isclose(abs(normalized_step), delta, rel_tol=1e-8):
                raise Invalid("Morris 轨迹的步长与设计层数不一致")
            effects[i].append((values[step + 1] - values[step]) / normalized_step)
    return {
        name: {"mu": fmean(effect), "mu_star": fmean(map(abs, effect)), "sigma": stdev(effect)}
        for name, effect in zip(names, effects, strict=True)
    }


def _sobol_indices(matrix, values, names):
    width = len(names) + 2
    midpoint = fmean(values)
    centered = [value - midpoint for value in values]
    a, b = centered[::width], centered[width - 1::width]
    variance = pvariance(a + b)
    if variance <= 0:
        raise Invalid("Sobol 基础样本输出方差为零")
    for first in range(0, len(matrix), width):
        for i in range(len(names)):
            expected = list(matrix[first])
            expected[i] = matrix[first + width - 1][i]
            if expected != matrix[first + i + 1]:
                raise Invalid("Sobol Saltelli 设计的 A、B、AB 间配对不一致")
    result = {}
    for i, name in enumerate(names):
        mixed = centered[i + 1::width]
        triples = list(zip(a, b, mixed, strict=True))
        result[name] = {"S1": fmean(y * (z - x) for x, y, z in triples) / variance,
                        "ST": 0.5 * fmean((x - z) ** 2 for x, _y, z in triples) / variance}
    return result


def _review_sensitivity(manifest, audit, evidence):
    if manifest.get("protocol") != "sensitivity/1.0":
        raise Invalid("期望 sensitivity/1.0 清单")
    origin = evidence.get(manifest["inputs"][0], "sensitivity.original_plan")
    plan_snapshot = evidence.get(manifest["plan"], "sensitivity.plan", local=True)
    if not plan_snapshot:
        return
    plan = _json(plan_snapshot)
    validate("experiment-sensitivity", plan)
    method, seed = plan["method"], plan["seed"]
    parameters = _index(plan["parameters"], "name")
    names = list(parameters)
    lower = [float(_number(p["lower"])) for p in parameters.values()]
    upper = [float(_number(p["upper"])) for p in parameters.values()]
    n = plan["sample_size"]
    config = manifest["method_config"]
    assumptions = {"independent": True, "distribution": "uniform", "deterministic": True, "rationale": plan["assumptions"]}
    if (manifest["assumptions"] != assumptions or not plan["assumptions"].strip()
            or plan["case_id"] != manifest["case_id"] or (origin and plan != _json(origin))
            or manifest["method"] != method or manifest["seed"] != seed
            or config["sample_seed"] != seed or config["sample_size"] != n
            or config["analysis_seed"] != (seed if method == "morris" else (seed or 1))):
        audit.issue("sensitivity.plan", "独立均匀、确定性、样本量、种子或清单输入与计划不一致。", "补充模型适用依据并固定计划与分析器设置。")
    if any(lo >= hi for lo, hi in zip(lower, upper, strict=True)) or (method == "sobol" and (n & (n - 1) or config["calc_second_order"] is not False)):
        raise Invalid("参数上下界无效或 Sobol 设计设置不符")
    _find_input(manifest, plan["script"], evidence, "sensitivity.evaluator")
    for output in manifest["outputs"]:
        evidence.get(output, "sensitivity.outputs", local=True)
    if manifest["failure"]:
        if manifest["indices"]:
            audit.issue("sensitivity.indices", "失败的分析仍提供指标结论。", "撤下指标并保留失败证据。")
        else:
            audit.uncertain("sensitivity.failure", f"实验未完成：{manifest['failure']}。", "确认失败原因后重试。")
        return
    snapshots = {name: evidence.get(manifest[name], f"sensitivity.{name}", local=True)
                 for name in ("design", "response", "indices")}
    if not all(snapshots.values()):
        return
    design = _json(snapshots["design"])
    x = [[float(_number(value)) for value in row] for row in design["samples"]]
    y = [float(_number(value)) for value in _json(snapshots["response"])["values"]]
    rows = n * (len(names) + (1 if method == "morris" else 2))
    if (design["parameters"] != names or manifest["design_shape"] != [rows, len(names)] or len(x) != rows
            or len(y) != rows or min(y) == max(y) or any(
                len(row) != len(names) or any(value < lo or value > hi for value, lo, hi in zip(row, lower, upper))
                for row in x
            )):
        raise Invalid("样本数量、范围、非恒定响应或表头不符合设计")
    if method == "morris":
        levels = config["morris_levels"]
        if type(levels) is not int or levels < 2 or levels % 2:
            raise Invalid("Morris 层数必须是至少为二的偶数")
        expected = _morris_indices(x, y, names, list(zip(lower, upper)), levels)
    else:
        expected = _sobol_indices(x, y, names)
    _, index_rows = _csv(snapshots["indices"][1])
    actual = _index(index_rows, "parameter")
    if set(actual) != set(expected) or any(
        not _same_number(actual.get(name, {}).get(field), value)
        for name, estimates in expected.items() for field, value in estimates.items()
    ):
        audit.issue("sensitivity.indices", "从保存的设计和响应重算的点估计与声明不符。", "用对应的采样和分析顺序重算。")
    columns_conf = ("mu_star_conf",) if method == "morris" else ("S1_conf", "ST_conf")
    if any(_number(row[key]) < 0 for row in actual.values() for key in columns_conf):
        audit.issue("sensitivity.intervals", "置信区间的半宽出现负数。", "重算自助区间。")
    audit.checks["sensitivity"] = {"method": method, "design_rows": rows, "point_estimates": expected}
    audit.uncertain("sensitivity.assumptions", "自动检查独立均匀设计与点估计。实际因素依赖性、模型确定性以及自助区间仍需确认。", "核对领域假设、模型版本和增加样本后的稳定性。")


CHECKERS = {
    "review-data": ("data-manifest", _review_data),
    "review-experiment": ("experiment-manifest", _review_experiment),
    "review-sensitivity": (None, _review_sensitivity),
}


def _finish(args, manifest, audit, evidence):
    verdict = "fail" if audit.failed() else "partial" if audit.issues else "pass"
    state = {"pass": "ok", "partial": "partial", "fail": "error"}[verdict]
    case = manifest.get("case_id", "invalid-manifest")
    if not isinstance(case, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", case) or len(case) > 64:
        case = "invalid-manifest"
    unresolved = [f"{item['location']} · {item['evidence']}" for item in audit.issues]
    report = {
        **envelope(args.run_id, case, state, evidence.refs.values(), unresolved),
        "verdict": verdict, "issues": audit.issues, "checks": audit.checks, "objective_recomputed": None,
    }
    validate("review", report)
    text = ["# Phase 3 独立证据评审", "", f"结论为 {verdict}。范围为 {audit.checks['scope']}。", ""]
    for item in audit.issues:
        text.extend([f"- **{item['severity']}** `{item['location']}` {item['evidence']}",
                     f"  建议 {item['recommendation']}"])
    if not audit.issues:
        text.append("所列自动检查未发现矛盾。")
    text.extend(["", "完整检查结果及重算依据见同目录的 review.json。"])
    print(write_run(args.run_id, {"review.json": report, "review.md": "\n".join(text)}))
    return 2 if verdict == "fail" else 0


def _run(args):
    audit = Audit()
    scope = args.audit_scope
    audit.checks["scope"] = scope
    manifest, ref = read_json(args.manifest)
    evidence = Evidence(args.manifest, args.source_root, ref, audit)
    if not isinstance(manifest, dict):
        manifest = {}
    try:
        schema, inspect = CHECKERS[scope]
        if schema is not None:
            validate(schema, manifest)
        inspect(manifest, audit, evidence)
    except (Invalid, KeyError, ValueError, TypeError, ArithmeticError) as error:
        audit.issue("manifest.contract", f"制品或证据协议错误：{error}。", "按对应输入模式重新生成记录。")
    return _finish(args, manifest, audit, evidence)


def register(subparsers):
    for scope, help_text in (
        ("review-data", "Verify data provenance, units, and transformations"),
        ("review-experiment", "Audit experiment pairing, results, and claims"),
        ("review-sensitivity", "Audit sensitivity assumptions, design, and estimates"),
    ):
        parser = subparsers.add_parser(scope, help=help_text)
        parser.add_argument("--manifest", required=True, type=Path)
        parser.add_argument("--run-id", required=True)
        parser.add_argument("--source-root", action="append", type=Path, default=[])
        parser.set_defaults(handler=_run, audit_scope=scope)
