"""Reattribute the frozen legacy generation report without inventing decisions.

The legacy report schema stored ``observed``/``claims`` but did not persist an
explicit ``decision``.  This module keeps those observations intact, separates
answer text, implicit empty-claims outcomes and server rejections, and then
re-applies the v2 atomic rubric to the stored answer text.  It is deliberately
not a replay or a replacement pass rate.
"""

from __future__ import annotations

from collections import Counter

from .generation_eval import grade_rubric, validate_dataset
from .text import ResearchError


def _turns(dataset):
    index = {}
    for case in dataset["cases"]:
        turns = case["turns"] if case["suite"] == "dialogue" else [case]
        for number, turn in enumerate(turns, 1):
            key = f"{case['id']}-t{number}" if case["suite"] == "dialogue" else case["id"]
            if key in index:
                raise ResearchError(f"评测集轮次 ID 重复：{key}")
            index[key] = (case, turn)
    return index


def _legacy_class(row):
    expected, observed = row.get("expected"), row.get("observed")
    claims = row.get("claims") if isinstance(row.get("claims"), list) else []
    if observed == "answered":
        return "answerTextRecorded"
    if observed == "insufficient" and not claims:
        return "implicitEmptyClaims"
    if observed == "rejected":
        return "serverRejected"
    return "otherLegacyOutcome"


def reattribute_legacy(report, dataset):
    """Return an auditable reattribution; raise on wrong report/dataset shape."""
    if not isinstance(report, dict) or report.get("schema") != 1:
        raise ResearchError("只能重归因 schema=1 的旧生成评测报告。")
    validate_dataset(dataset)
    if dataset.get("schema") != 2:
        raise ResearchError("重归因需要 schema=2 的原子 rubric 评测集。")
    rows = report.get("cases")
    if not isinstance(rows, list) or not rows:
        raise ResearchError("旧生成评测报告缺少 cases。")
    turns = _turns(dataset)
    seen = set()
    output = []
    classes = Counter()
    positives = Counter()
    negatives = Counter()
    rubric_only = Counter()
    recovered, unresolved, rejected = [], [], []
    for row in rows:
        if not isinstance(row, dict) or row.get("id") not in turns:
            raise ResearchError(f"旧报告案例无法与 v2 评测集对应：{row.get('id') if isinstance(row, dict) else None}")
        if row["id"] in seen:
            raise ResearchError(f"旧报告案例 ID 重复：{row['id']}")
        seen.add(row["id"])
        _case, turn = turns[row["id"]]
        if row.get("expected") != turn["expected"]:
            raise ResearchError(f"旧报告与 v2 的预期不一致：{row['id']}")
        kind = _legacy_class(row)
        classes[kind] += 1
        bucket = positives if row["expected"] == "answered" else negatives
        bucket[kind] += 1
        old_results = row.get("rubricResults") if isinstance(row.get("rubricResults"), list) else []
        old_passed = bool(old_results) and all(item.get("covered") and item.get("grounded") for item in old_results)
        atomic = grade_rubric(row, turn.get("rubric", []))
        atom_passed = bool(atomic) and all(item["covered"] and item["grounded"] for item in atomic)
        positive_text = row["expected"] == "answered" and kind == "answerTextRecorded"
        if positive_text:
            rubric_only["rows"] += 1
            rubric_only["atoms"] += len(atomic)
            rubric_only["covered"] += sum(item["covered"] for item in atomic)
            rubric_only["grounded"] += sum(item["grounded"] for item in atomic)
            rubric_only["fullyPassedRows"] += atom_passed
            if old_passed:
                rubric_only["legacyFullyPassedRows"] += 1
            elif atom_passed:
                recovered.append({"id": row["id"], "oldFailedRubricIds": [item["id"] for item in old_results if not (item.get("covered") and item.get("grounded"))]})
            else:
                unresolved.append({
                    "id": row["id"],
                    "oldFailedRubricIds": [item["id"] for item in old_results if not (item.get("covered") and item.get("grounded"))],
                    "atomicFailures": [item for item in atomic if not (item["covered"] and item["grounded"])],
                })
        if kind == "serverRejected":
            rejected.append({"id": row["id"], "expected": row["expected"], "reason": row.get("reason", ""), "storedClaims": len(row.get("claims") or []), "atomicItems": len(atomic)})
        output.append({
            "id": row["id"], "expected": row["expected"], "legacyObserved": row.get("observed"),
            "legacyOutcomeClass": kind, "legacyDecision": row.get("decision", "未记录"),
            "legacyWellFormed": row.get("wellFormed"), "legacyPassed": row.get("passed"),
            "legacyReason": row.get("reason", ""), "legacyClaims": len(row.get("claims") or []),
            "atomicRubric": atomic,
            "atomicFullPass": atom_passed if row["expected"] == "answered" else None,
            "atomicAuditOnly": not positive_text,
            "regradeNotOfficial": True,
        })
    if seen != set(turns):
        raise ResearchError("旧报告案例集合与 v2 评测集不一致。")
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    return {
        "schema": 1,
        "kind": "legacy-generation-reattribution",
        "source": {"reportSchema": report["schema"], "legacyModel": report.get("settings", {}).get("model"), "legacySummary": summary},
        "rules": {
            "explicitDecisionRecordedByLegacyReport": 0,
            "officialV2PassRateComputed": False,
            "reason": "旧报告没有保存每条的显式 decision；本文件只重归因旧观察并重算旧回答文本的 v2 rubric，不是一次新协议重跑，不产生替代通过率。",
        },
        "legacyOutcomeClasses": dict(classes),
        "byExpected": {"answered": dict(positives), "abstain": dict(negatives)},
        "atomicRubricOnPositiveRecordedAnswerTexts": dict(rubric_only),
        "legacyRubricFailuresRecoveredByAtomic": recovered,
        "legacyRubricFailuresRemainingOnRecordedAnswerTexts": unresolved,
        "legacyServerRejections": rejected,
        "notes": [
            "旧 insufficient 且 claims=[] 共 17 条只记为 implicitEmptyClaims；旧报告未记录 decision，不能当作已证明的显式 abstain。",
            "旧 answered 共 108 条只证明保存了回答文本与引用，其中 12 条的 expected 是 abstain，不能算正确拒答。",
            "旧 rejected 共 3 条没有保存原始回答文本；本工具保留旧失败理由，不猜测其隐藏草稿，也不把这 3 条的 18 个原子要点算进回答文本覆盖率。",
            "对旧回答文本重新套用的 v2 rubric 仍是词汇/同引文匹配代理，不是人工语义真值，也不能改变旧失败的原记录。",
        ],
        "cases": output,
    }


def reattribution_markdown(result):
    old = result["source"]["legacySummary"]
    cls = result["legacyOutcomeClasses"]
    rubric = result["atomicRubricOnPositiveRecordedAnswerTexts"]
    lines = [
        "# 旧生成评测报告重归因（不替代真实重跑）", "",
        f"- 旧报告 schema 1；旧模型 `{result['source']['legacyModel']}`；旧记录 strictPassed {old.get('strictPassed')}/{old.get('cases')}。",
        "- 该数字按旧口径保留在原始报告。旧报告没有保存任何一条显式 `decision`，因此这里不计算新协议通过率。",
        f"- 旧观察：{', '.join(f'{key}={value}' for key, value in sorted(result['legacyOutcomeClasses'].items()))}。",
        "", "## 旧观察如何归类", "",
        "| 旧保存结果 | 条数 | 新协议下的可确认事实 |", "| --- | ---: | --- |",
        f"| answered，正/负预期 | {cls.get('answerTextRecorded', 0)}（{result['byExpected']['answered'].get('answerTextRecorded', 0)}/{result['byExpected']['abstain'].get('answerTextRecorded', 0)}） | 有回答文本和引用；未记录显式 decision。负向预期中的 12 条是回答了应拒答问题，不是正确拒答。 |",
        f"| insufficient 且 claims 空 | {cls.get('implicitEmptyClaims', 0)} | 只证明旧系统得到了空 claims；没有显式 decision，不能算已证明的正确拒答。 |",
        f"| rejected | {cls.get('serverRejected', 0)} | 服务端旧校验拒绝，不是 abstain；旧报告没有保存原始回答，具体原因只能照录旧理由。 |",
        "", "## 把 v2 原子 rubric 重套到旧回答文本（仅审计）", "",
        f"- 适用于旧报告已保存回答且预期 answered 的 {rubric.get('rows')} 条；这不包含 3 条 rejected 空文本，也不包含 12 条负向回答文本。",
        f"- 原子要点 {rubric.get('covered')}/{rubric.get('atoms')} 被文本覆盖，{rubric.get('grounded')}/{rubric.get('atoms')} 同时在同一结论的引用中匹配；{rubric.get('fullyPassedRows')}/{rubric.get('rows')} 条全部原子通过（旧规则全通过 {rubric.get('legacyFullyPassedRows')}/{rubric.get('rows')}）。",
        "",
        "### 旧多组规则失败、拆成原子后全部通过的样本", "",
    ]
    if result["legacyRubricFailuresRecoveredByAtomic"]:
        for item in result["legacyRubricFailuresRecoveredByAtomic"]:
            lines.append(f"- `{item['id']}`：旧失败规则 `{', '.join(item['oldFailedRubricIds'])}`；在保存的回答文本里所有原子词组都逐项命中且各自的引用匹配。可复核 JSON 中逐原子结果。旧计分把同一条复合规则强行作为一个 AND 单元；这是计分粒度差异，不是模型新回答了。")
    else:
        lines.append("无。")
    lines += ["", "### 即便拆成原子仍未在旧回答中匹配的要点", ""]
    if result["legacyRubricFailuresRemainingOnRecordedAnswerTexts"]:
        for item in result["legacyRubricFailuresRemainingOnRecordedAnswerTexts"]:
            lines.append(f"- `{item['id']}`：")
            for failure in item["atomicFailures"]:
                state = "文本未命中" if not failure["covered"] else "文本命中但引文未支撑"
                lines.append(f"  - `{failure['id']}`：{state}（{failure['label']}）。")
    else:
        lines.append("无。")
    lines += ["", "### 旧 rejected 的隐藏草稿边界", ""]
    for item in result["legacyServerRejections"]:
        lines.append(f"- `{item['id']}`：旧观察 {item['expected']} 预期 answered，旧理由“{item['reason']}”；保存的 claims 数为 {item['storedClaims']}。原始草稿未保存在报告中，不能从结果表断言其中是否有证据；不把它当成拒答，也不猜测新协议会通过。")
    lines.extend([
        "", "## 口径", "",
        "- 旧 17 条 implicitEmptyClaims 被旧口径算作 17 条 abstainCorrect；重归因将其单列。新协议要求显式 `decision=abstain`、无 claims 且校验为非空理由，旧记录没有该字段。",
        "- 本报告不替换旧冻结报告；正式新协议结论以另一次真实 re-run 的 schema 2 报告为准。",
    ])
    return "\n".join(lines) + "\n"
