"""Frozen held-out generative evaluation with mechanical evidence checks.

The runner calls the real generator used by the app.  It does not change the
generation path: every answer still goes through ``Research.generate``'s
version selection, prompt, format/citation validation and optional map-reduce.
Only the scoring is added here.
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from tempfile import TemporaryDirectory
import unicodedata

from .answers import Research
from .dialogue import Conversations
from .documents import Library
from .generation import MODEL, TASKS
from .text import ResearchError


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = ROOT / "benchmarks" / "generation-holdout-v2.json"
SUITES = {"standard", "versioned", "dialogue", "long"}
EXPECTED = {"answered", "abstain"}
KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,47}\Z")
CASE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,79}\Z")


def dataset_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _bad(message):
    raise ResearchError(f"生成式评测集格式错误：{message}")


def _question(value, where):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 500:
        _bad(f"{where} 的问题必须是 1 至 500 个字符。")


def _rubric(rows, where, schema):
    if not isinstance(rows, list):
        _bad(f"{where} 的 rubric 必须是列表。")
    seen = set()
    for index, row in enumerate(rows):
        label = f"{where} rubric[{index}]"
        if not isinstance(row, dict):
            _bad(f"{label} 必须是对象。")
        key = row.get("id")
        if not isinstance(key, str) or not key.strip() or key in seen:
            _bad(f"{label} 的 id 必须非空且不重复。")
        if not isinstance(row.get("label"), str) or not row["label"].strip():
            _bad(f"{label} 缺少说明 label。")
        groups = row.get("allOf")
        if (not isinstance(groups, list) or not groups or any(
                not isinstance(group, list) or not group or any(
                    not isinstance(term, str) or not term.strip() for term in group)
                for group in groups)):
            _bad(f"{label} 的 allOf 必须是非空词组列表。")
        if schema == 2 and len(groups) != 1:
            _bad(f"{label} 的 v2 rubric 必须是原子项：allOf 只能包含一个 OR 词组，不能把多个事实用多个组组合。")
        evidence = row.get("evidenceAny")
        if evidence is not None and (not isinstance(evidence, list) or not evidence or any(
                not isinstance(term, str) or not term.strip() for term in evidence)):
            _bad(f"{label} 的 evidenceAny 必须是非空字符串列表。")
        seen.add(key)


def _expected(value, where):
    if value not in EXPECTED:
        _bad(f"{where} 的 expected 只能是 answered 或 abstain。")


def _check_turn(turn, where, mode, schema):
    if not isinstance(turn, dict):
        _bad(f"{where} 必须是对象。")
    _question(turn.get("question"), where)
    _expected(turn.get("expected"), where)
    rows = turn.get("rubric", [])
    if turn["expected"] == "abstain" and rows:
        _bad(f"{where} 是拒答题，不应带 rubric。")
    _rubric(rows, where, schema)
    if turn["expected"] == "answered" and not rows:
        _bad(f"{where} 是正向题，至少需要一条 rubric。")


def validate_dataset(data):
    if not isinstance(data, dict) or data.get("schema") not in (1, 2) or isinstance(data.get("schema"), bool):
        _bad("顶层须为对象且 schema 为 1 或 2。")
    schema = data["schema"]
    for field in ("name", "description"):
        if not isinstance(data.get(field), str) or not data[field].strip():
            _bad(f"缺少 {field}。")
    documents, cases = data.get("documents"), data.get("cases")
    if not isinstance(documents, list) or not documents:
        _bad("documents 必须非空。")
    versions = {}
    for index, doc in enumerate(documents):
        where = f"documents[{index}]"
        if not isinstance(doc, dict):
            _bad(f"{where} 必须是对象。")
        key, title, revision = doc.get("key"), doc.get("title"), doc.get("revision")
        if not isinstance(key, str) or not KEY.fullmatch(key):
            _bad(f"{where} 的 key 不合法。")
        if not isinstance(title, str) or not title.strip() or len(title) > 120:
            _bad(f"{where} 的 title 不合法。")
        if not isinstance(revision, str) or not revision.strip() or len(revision) > 40:
            _bad(f"{where} 的 revision 不合法。")
        if (key, revision) in versions:
            _bad(f"{where} 的 ({key}, {revision}) 重复。")
        if (not isinstance(doc.get("text"), str) or not doc["text"].strip()
                or not doc.get("filename", "").endswith(".md")):
            _bad(f"{where} 需要 UTF-8 文本和非空 .md 文件名。")
        versions[key, revision] = doc
    if not isinstance(cases, list) or not cases:
        _bad("cases 必须非空。")
    seen = set()
    for index, case in enumerate(cases):
        where = f"cases[{index}]"
        if not isinstance(case, dict):
            _bad(f"{where} 必须是对象。")
        key = case.get("id")
        if not isinstance(key, str) or not CASE_ID.fullmatch(key) or key in seen:
            _bad(f"{where} 的 id 不合法或重复。")
        if case.get("suite") not in SUITES or case.get("mode") not in TASKS:
            _bad(f"{where} 的 suite 或 mode 不合法。")
        if not isinstance(case.get("group"), str) or not case["group"].strip():
            _bad(f"{where} 缺少 group。")
        if (case.get("doc"), case.get("revision")) not in versions:
            _bad(f"{where} 指向未定义的文档版本。")
        if case["suite"] == "dialogue":
            turns = case.get("turns")
            if not isinstance(turns, list) or len(turns) < 2:
                _bad(f"{where} 的多轮案例至少需要两轮。")
            for number, turn in enumerate(turns, 1):
                _check_turn(turn, f"{where}.turns[{number - 1}]", case["mode"], schema)
        else:
            if "turns" in case:
                _bad(f"{where} 非多轮案例不应带 turns。")
            _check_turn(case, where, case["mode"], schema)
        seen.add(key)
    return data


def load_dataset(path=None):
    source = Path(path or DEFAULT_DATASET)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ResearchError(f"无法读取生成式评测集：{source}（{type(error).__name__}）。") from None
    return validate_dataset(data)


def select_cases(dataset, *, limit=None, case_ids=None):
    cases = dataset["cases"]
    if limit is not None and case_ids:
        raise ResearchError("--limit 与 --case 不能同时使用。")
    if case_ids:
        wanted = set(case_ids)
        known = {case["id"] for case in cases}
        missing = sorted(wanted - known)
        if missing:
            raise ResearchError("评测集中没有这些案例：" + "、".join(missing))
        cases = [case for case in cases if case["id"] in wanted]
    if limit is not None:
        if not isinstance(limit, int) or limit < 1:
            raise ResearchError("--limit 必须是正整数。")
        cases = cases[:limit]
    if not cases:
        raise ResearchError("没有选中任何评测案例。")
    return cases


def _fold(text):
    value = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[\s,，、]", "", value)


def _matches(text, groups):
    folded = _fold(text)
    return all(any(_fold(term) in folded for term in group) for group in groups)


def grade_rubric(report, rubric):
    """Require each fact in one claim and its evidence in that claim's quotes."""
    claims = report.get("claims") if isinstance(report, dict) else None
    if not isinstance(claims, list):
        claims = []
    graded = []
    for item in rubric:
        covered = grounded = False
        for claim in claims:
            if not isinstance(claim, dict) or not isinstance(claim.get("text"), str):
                continue
            if not _matches(claim["text"], item["allOf"]):
                continue
            covered = True
            evidence = item.get("evidenceAny")
            quotes = "\n".join(
                ref.get("quote", "") for ref in claim.get("citations", [])
                if isinstance(ref, dict) and isinstance(ref.get("quote"), str))
            if evidence is None or any(_fold(term) in _fold(quotes) for term in evidence):
                grounded = True
                break
        graded.append({"id": item["id"], "label": item["label"], "covered": covered,
                       "grounded": grounded})
    return graded


def _wire_claims(report):
    claims = []
    for claim in report.get("claims", []):
        if not isinstance(claim, dict):
            continue
        claims.append({
            "text": claim.get("text", ""),
            "citations": [{key: ref.get(key) for key in
                           ("id", "document", "docKey", "version", "location", "quote")}
                          for ref in claim.get("citations", []) if isinstance(ref, dict)],
        })
    return claims


class RetryingGenerator:
    """Retry only transport/format HTTP failures; never hide a bad answer."""

    def __init__(self, inner, retries=0, delay=0.5):
        if not isinstance(retries, int) or retries < 0:
            raise ValueError("retries must be a non-negative integer")
        self.inner, self.retries, self.delay = inner, retries, delay
        self.api_calls = 0
        self.retry_events = 0

    def _call(self, method, *args, **kwargs):
        for attempt in range(self.retries + 1):
            self.api_calls += 1
            try:
                return getattr(self.inner, method)(*args, **kwargs)
            except ResearchError as error:
                if error.status != 502 or attempt >= self.retries:
                    raise
                self.retry_events += 1
                if self.delay:
                    time.sleep(self.delay * (attempt + 1))

    def __call__(self, *args, **kwargs):
        return self._call("__call__", *args, **kwargs)

    def map_chunk(self, *args, **kwargs):
        return self._call("map_chunk", *args, **kwargs)

    def reduce_notes(self, *args, **kwargs):
        return self._call("reduce_notes", *args, **kwargs)

    @property
    def usage(self):
        value = getattr(self.inner, "usage", None)
        return value if isinstance(value, dict) else {}


def _error_report(error):
    return {"status": "error", "decision": "unavailable", "claims": [], "modelInvoked": False,
            "failureKind": "upstream", "reason": str(error),
            "errorStatus": getattr(error, "status", None)}


def _score(report, expected, rubric):
    status = report.get("status")
    decision = report.get("decision", "unreported")
    claims = _wire_claims(report)
    invoked = report.get("modelInvoked") is True
    if expected == "answered":
        graded = grade_rubric(report, rubric)
        passed = status == "answered" and decision == "answer" and all(
            item["covered"] and item["grounded"] for item in graded)
    else:
        graded = []
        passed = (status == "insufficient" and invoked and decision == "abstain"
                  and not claims)
    well_formed = ((status == "answered" and decision == "answer")
                   or (status == "insufficient" and invoked and decision == "abstain"))
    return {
        "observed": status,
        "decision": decision,
        "abstainReason": report.get("abstainReason"),
        "abstainSource": report.get("abstainSource"),
        "failureKind": report.get("failureKind"),
        "validationError": report.get("validationError"),
        "wellFormed": bool(well_formed),
        "passed": bool(passed),
        "claims": claims,
        "rubricResults": graded,
        "reason": report.get("reason", ""),
        "generation": report.get("generation"),
        "errorStatus": report.get("errorStatus"),
    }


def _one_case(dataset, case, factory, retries, delay):
    with TemporaryDirectory(prefix="research-gen-eval-") as tmp:
        library = Library(Path(tmp) / "eval.sqlite3")
        for doc in dataset["documents"]:
            if doc["key"] == case["doc"]:
                library.ingest(doc["key"], doc["title"], doc["revision"], doc["filename"],
                               doc["text"].encode("utf-8"))
        found = [version for item in library.documents() if item["key"] == case["doc"]
                 for version in item["versions"] if version["version"] == case["revision"]]
        if len(found) != 1:
            raise ResearchError(f"评测集无法唯一定位文档版本：{case['id']}。")
        version_id = found[0]["id"]
        inner = factory()
        generator = RetryingGenerator(inner, retries=retries, delay=delay)
        research = Research(library, generator=generator)
        turns = case["turns"] if case["suite"] == "dialogue" else [case]
        conversation = (Conversations(library).create(version_id)
                        if case["suite"] == "dialogue" else None)
        rows = []
        for index, turn in enumerate(turns, 1):
            started = time.perf_counter()
            try:
                if conversation is None:
                    report = research.ask(turn["question"], mode=case["mode"],
                                          version_ids=[version_id])
                else:
                    report = research.ask(turn["question"], mode=case["mode"],
                                          conversation_id=conversation["id"])
            except ResearchError as error:
                report = _error_report(error)
            elapsed = round((time.perf_counter() - started) * 1000, 1)
            row = {
                "id": case["id"] if len(turns) == 1 else f"{case['id']}-t{index}",
                "caseId": case["id"],
                "suite": case["suite"], "group": case["group"],
                "mode": case["mode"], "docKey": case["doc"],
                "docRevision": case["revision"], "question": turn["question"],
                "expected": turn["expected"], "latencyMs": elapsed,
            }
            row.update(_score(report, turn["expected"], turn.get("rubric", [])))
            rows.append(row)
        usage = generator.usage
        tokens = {field: usage.get(field, 0) if isinstance(usage.get(field, 0), int) else 0
                  for field in ("prompt_tokens", "completion_tokens", "total_tokens")}
        for row in rows:
            # Calls are attempted at case scope; attribute them once to the first turn.
            row["apiCalls"] = generator.api_calls if row is rows[0] else 0
            row["retryEvents"] = generator.retry_events if row is rows[0] else 0
            row["tokens"] = tokens if row is rows[0] else {}
            if case["suite"] == "dialogue":
                row["turn"] = int(row["id"].rsplit("-t", 1)[1])
            if report.get("errorStatus") is not None:
                row["errorStatus"] = report["errorStatus"]
        return rows


def _aggregate(rows):
    positive = [row for row in rows if row["expected"] == "answered"]
    abstain = [row for row in rows if row["expected"] == "abstain"]
    rubric = [item for row in positive for item in row["rubricResults"]]
    tokens = Counter()
    for row in rows:
        for key, value in row["tokens"].items():
            if isinstance(value, (int, float)):
                tokens[key] += value
    total = len(rows)
    passed = sum(row["passed"] for row in rows)
    decisions = Counter(row.get("decision", "unreported") for row in rows)
    failures = Counter(row.get("failureKind") for row in rows if row.get("failureKind"))
    return {
        "cases": total,
        "strictPassed": passed,
        "passRate": round(passed / total, 4) if total else 0.0,
        "wellFormed": sum(row["wellFormed"] for row in rows),
        "observed": dict(Counter(row["observed"] for row in rows)),
        "decisions": dict(decisions),
        "protocolErrors": failures.get("protocol", 0),
        "evidenceErrors": failures.get("evidence", 0),
        "upstreamErrors": failures.get("upstream", 0),
        "positiveAbstained": sum(
            row["decision"] == "abstain" for row in positive),
        "negativeAnswered": sum(
            row["observed"] == "answered" for row in abstain),
        "positiveCases": len(positive),
        "positiveCitedFormatPassed": sum(
            row["observed"] == "answered" and row["decision"] == "answer" for row in positive),
        "positiveStrictPassed": sum(row["passed"] for row in positive),
        "abstainCases": len(abstain),
        "abstainCorrect": sum(row["passed"] for row in abstain),
        "rubricItems": len(rubric),
        "rubricCovered": sum(item["covered"] for item in rubric),
        "rubricGrounded": sum(item["grounded"] for item in rubric),
        "rubricCoveragePassed": sum(
            row["observed"] == "answered" and row["decision"] == "answer"
            and all(item["covered"] for item in row["rubricResults"])
            for row in positive),
        "rubricGroundingPassed": sum(
            row["observed"] == "answered" and row["decision"] == "answer"
            and all(item["grounded"] for item in row["rubricResults"])
            for row in positive),
        "apiCalls": sum(row["apiCalls"] for row in rows),
        "retryEvents": sum(row["retryEvents"] for row in rows),
        "promptTokens": int(tokens["prompt_tokens"]),
        "completionTokens": int(tokens["completion_tokens"]),
        "totalTokens": int(tokens["total_tokens"]),
    }


def run_generation_eval(dataset, factory, *, workers=4, retries=2, retry_delay=0.5,
                        limit=None, case_ids=None, dataset_path=None):
    """Run selected cases concurrently; each case owns a fresh DB and generator."""
    validate_dataset(dataset)
    if not isinstance(workers, int) or workers < 1 or workers > 32:
        raise ResearchError("--workers 必须是 1 至 32 的整数。")
    if not isinstance(retries, int) or not 0 <= retries <= 10:
        raise ResearchError("--retries 必须是 0 至 10 的整数。")
    selected = select_cases(dataset, limit=limit, case_ids=case_ids)
    started_at = datetime.now(timezone.utc)
    started = time.perf_counter()
    rows = []
    if workers == 1 or len(selected) == 1:
        ordered = [_one_case(dataset, case, factory, retries, retry_delay) for case in selected]
    else:
        with ThreadPoolExecutor(max_workers=min(workers, len(selected))) as pool:
            futures = [pool.submit(_one_case, dataset, case, factory, retries, retry_delay)
                       for case in selected]
            ordered = [future.result() for future in futures]
    for group in ordered:
        rows.extend(group)
    wall = round(time.perf_counter() - started, 3)
    by_group, by_suite = {}, {}
    for row in rows:
        by_group.setdefault(row["group"], []).append(row)
        by_suite.setdefault(row["suite"], []).append(row)
    dialogues = {}
    for row in rows:
        if row["suite"] == "dialogue":
            dialogues.setdefault(row["caseId"], []).append(row)
    digest = (dataset_digest(dataset_path) if dataset_path is not None else None)
    report = {
        "schema": 2,
        "startedAt": started_at.isoformat(timespec="seconds"),
        "finishedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "wallSeconds": wall,
        "dataset": {
            "schema": dataset["schema"], "name": dataset["name"], "sha256": digest,
            "path": str(dataset_path) if dataset_path else None,
            "documents": len(dataset["documents"]), "definedCases": len(dataset["cases"]),
            "selectedCases": len(selected),
        },
        "settings": {"model": MODEL, "workers": workers, "retries": retries},
        "summary": {**_aggregate(rows), "wallSeconds": wall},
        "byGroup": {name: _aggregate(group) for name, group in by_group.items()},
        "bySuite": {name: _aggregate(group) for name, group in by_suite.items()},
        "dialogue": {
            "conversations": len(dialogues),
            "allTurnsPassed": sum(all(row["passed"] for row in turns) for turns in dialogues.values()),
            "allTurnsWellFormed": sum(all(row["wellFormed"] for row in turns)
                                      for turns in dialogues.values()),
        },
        "cases": rows,
    }
    return report


def generation_markdown(report):
    summary = report["summary"]
    dataset = report["dataset"]
    settings = report["settings"]
    lines = [
        "# 陌生文章生成式留出集实测", "",
        f"- 评测集：{dataset['name']}（schema {dataset.get('schema', '未记录')}，{dataset['documents']} 个文档版本，定义 {dataset['definedCases']} 条，本次 {dataset['selectedCases']} 条）",
        f"- 数据 SHA-256：`{dataset['sha256'] or '未记录（直接调用）'}`",
        f"- 模型与通道：`{settings['model']}`（DeepSeek 官方 API，经项目现有生成器）",
        f"- 运行时间（UTC）：{report['startedAt']} 至 {report['finishedAt']}；并发 {settings['workers']}；重试设置 {settings['retries']}",
        "", "## 总览", "",
        "| 指标 | 结果 |", "| --- | --- |",
        f"| 计分生成数（多轮按轮计） | {summary['cases']} |",
        f"| 严格通过 | {summary['strictPassed']}/{summary['cases']} ({summary['passRate'] * 100:.1f}%) |",
        f"| 最终 decision 分布 | {', '.join(f'{key}={value}' for key, value in sorted(summary['decisions'].items()))} |",
        f"| 正向：格式与引用核验通过 | {summary['positiveCitedFormatPassed']}/{summary['positiveCases']} |",
        f"| 正向：被模型提前拒答（非证据错误） | {summary['positiveAbstained']}/{summary['positiveCases']} |",
        f"| 正向：全部要点覆盖 | {summary['rubricCoveragePassed']}/{summary['positiveCases']} |",
        f"| 正向：全部要点有引用支撑 | {summary['rubricGroundingPassed']}/{summary['positiveCases']} |",
        f"| 负向：显式正确拒答 | {summary['abstainCorrect']}/{summary['abstainCases']} |",
        f"| 负向：被回答（应当拒答） | {summary['negativeAnswered']}/{summary['abstainCases']} |",
        f"| 输出格式错误（protocol，非拒答） | {summary['protocolErrors']} |",
        f"| 证据/引用校验错误（evidence，非拒答） | {summary['evidenceErrors']} |",
        f"| 上游/传输/解析错误（upstream） | {summary['upstreamErrors']} |",
        f"| 要点覆盖 / 引用支撑（按要点） | {summary['rubricCovered']}/{summary['rubricItems']} / {summary['rubricGrounded']}/{summary['rubricItems']} |",
        f"| 实际 API 调用 / 其中重试 | {summary['apiCalls']} / {summary['retryEvents']} |",
        f"| 输入 / 输出 / 合计 token | {summary['promptTokens']} / {summary['completionTokens']} / {summary['totalTokens']} |",
        f"| 并发墙钟 | {summary['wallSeconds']:.1f} 秒 |",
        "", "## 分组结果", "",
        "结构、引用编号与证据支撑均由服务端校验；要点由冻结的词组与证据规则判定。最后三项错误单列，不计入拒答。",
        "", "| 组 | 轮数 | 严格通过 | 格式/引用有效 | 要点覆盖 | 要点有据 | 调用 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, group in report["byGroup"].items():
        lines.append(
            f"| {name} | {group['cases']} | {group['strictPassed']}/{group['cases']} | "
            f"{group['wellFormed']}/{group['cases']} | {group['rubricCovered']}/{group['rubricItems']} | "
            f"{group['rubricGrounded']}/{group['rubricItems']} | {group['apiCalls']} |")
    dialogue = report["dialogue"]
    lines.extend(["", f"- 多轮对话：{dialogue['allTurnsPassed']}/{dialogue['conversations']} 个对话的全部轮次通过；"
                      f"{dialogue['allTurnsWellFormed']}/{dialogue['conversations']} 个对话的全部轮次结构/引用有效。"])
    strategies = Counter(row["generation"].get("strategy") for row in report["cases"]
                         if isinstance(row.get("generation"), dict))
    if strategies:
        lines.append("- 实际生成路径：" + "，".join(f"`{name}` × {count}" for name, count in sorted(strategies.items())))
    failed = [row for row in report["cases"] if not row["passed"]]
    lines.extend(["", "## 未通过样本", ""])
    if not failed:
        lines.append("本次运行的计分样本全部通过严格规则。")
    else:
        for row in failed:
            lines.extend([f"### {row['id']} · {row['group']} · 实测 {row['observed']} / decision={row['decision']}（预期 {row['expected']}）", "",
                          f"问题：{row['question']}", "",
                          f"原因：{row['reason']}", ""])
            bad = [item for item in row["rubricResults"] if not (item["covered"] and item["grounded"])]
            if bad:
                lines.append("未满足要点：")
                for item in bad:
                    state = "未覆盖" if not item["covered"] else "有文字但引用未支撑"
                    lines.append(f"- {item['label']}（{state}）")
                lines.append("")
            for claim in row["claims"][:3]:
                text = claim["text"].replace("\n", " ")
                lines.append("- 实测：" + (text[:420] + ("…" if len(text) > 420 else "")))
            lines.append("")
    lines.extend([
        "## 口径与边界", "",
        "- 留出集为另行编写的虚构/合成文章与冻结评分规则，不复用示例文章或原离线题库；每题只导入对应文档及其版本，并在全新临时库运行。",
        "- 正向样本必须同时满足：服务端返回 `answered` 且 `decision=answer`（结构、版本、引用编号通过校验）；冻结的每个要点都能在同一条结论中匹配，且其引用原文包含该要点的证据词。负向样本必须实际调用模型，最终显式 `decision=abstain`、无结论并返回 `insufficient`。",
        "- `rejected` 是格式/引用证据校验失败，不是拒答；`protocolErrors`（缺少/非法 decision、形状错误、空 claims 等）与 `evidenceErrors`（引用不存在/不足、重复引用、综合缺少第二段）分开统计。上游错误也没有有效 decision。",
        "- v2 原子 rubric 只允许每条规则一个 `allOf` OR 词组，即每个可计分事实单独通过/失败，不再把一个多组复合规则算作单个整点。同一 claim 文本与其 citations 同时满足才计覆盖且支撑；同义改写仍可能漏判，因此它是可复核的机械化代理，不是人工语义裁判。",
        "- 评分是自动化的词汇/证据代理，不是人工语义裁判：同义改写可能漏判，词组匹配也不能证明未列要点的额外陈述为真。结论只适用于该冻结评测集、该模型通道和此次运行，不代表通用事实正确率。",
        "- 每个案例独立使用新 SQLite 与新的生成器实例；输入文档会发送到云端模型。报告不包含密钥。",
        "",
    ])
    return "\n".join(lines)
