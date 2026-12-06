"""Run a fixed question set against the same document split and version scope."""

import json
from math import fsum
from pathlib import Path

from .answers import Research
from .text import ResearchError


def load_questions(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    rows = data.get("questions") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ResearchError("评测集须包含非空的 questions 列表。")
    seen = set()
    for item in rows:
        if not isinstance(item, dict):
            raise ResearchError("评测题必须是对象。")
        key, question, expected = item.get("id"), item.get("question"), item.get("expected")
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ResearchError("评测题 ID 必须非空且唯一。")
        if not isinstance(question, str) or not 4 <= len(question.strip()) <= 500:
            raise ResearchError(f"评测题 {key} 的问题格式无效。")
        if expected not in ("answer", "abstain"):
            raise ResearchError(f"评测题 {key} 须标记 answer 或 abstain。")
        kind = item.get("type", "未分类")
        if not isinstance(kind, str) or not kind.strip():
            raise ResearchError(f"评测题 {key} 的题型必须是非空字符串。")
        excerpt = item.get("contains")
        if expected == "answer" and (not isinstance(excerpt, str) or not excerpt.strip()):
            raise ResearchError(f"评测题 {key} 缺少非空标注原文。")
        only = item.get("only")
        if only is not None and (not isinstance(only, list) or not only or any(
                not isinstance(pin, dict) or not all(isinstance(pin.get(name), str) and pin[name].strip()
                                                   for name in ("key", "version")) for pin in only)):
            raise ResearchError(f"评测题 {key} 的文档版本范围格式无效。")
        seen.add(key)
    return rows


def evaluate(library, questions):
    index = {(doc["key"], version["version"]): version["id"]
             for doc in library.documents() for version in doc["versions"]}
    totals = {}
    for strategy in ("baseline", "hybrid"):
        results = []
        for item in questions:
            only = item.get("only")
            try:
                selected = [index[entry["key"], entry["version"]] for entry in only] if only else None
            except KeyError as error:
                raise ResearchError(f"题 {item['id']} 指定了未导入的源版本。") from error
            report = Research(library).ask(item["question"], version_ids=selected, strategy=strategy)
            is_positive = item["expected"] == "answer"
            good_rank = None
            if is_positive:
                def located(ref):
                    return (not item.get("document") or item["document"] == ref["docKey"]) and (
                        not item.get("version") or item["version"] == ref["version"])
                correct = any(item["contains"] in claim["text"] and any(located(ref) for ref in claim["citations"])
                              for claim in report["claims"])
                good_rank = next((n for n, ref in enumerate(report["evidence"], 1)
                                  if located(ref) and item["contains"] in ref["text"]), None)
            else:
                correct = report["status"] == "insufficient"
            results.append({"id": item["id"], "type": item.get("type", "未分类"),
                            "question": item["question"], "expected": item["expected"],
                            "expectedExcerpt": item.get("contains"), "observed": report["status"],
                            "correct": correct, "referenceRank": good_rank, "reason": report["reason"],
                            "claims": report["claims"],
                            "topLocation": [{k: ref[k] for k in ("document", "version", "location", "score")}
                                            for ref in report["evidence"][:3]]})
        positive = [row for row in results if row["expected"] == "answer"]
        negative = [row for row in results if row["expected"] == "abstain"]
        by_type = {}
        for row in results:
            group = by_type.setdefault(row["type"], {"correct": 0, "questions": 0})
            group["questions"] += 1
            group["correct"] += 1 if row["correct"] else 0
        totals[strategy] = {
            "correct": sum(row["correct"] for row in results), "questions": len(results),
            "answersCorrect": sum(row["correct"] for row in positive), "answerCases": len(positive),
            "abstentionsCorrect": sum(row["correct"] for row in negative), "abstainCases": len(negative),
            "citationRecallAt3Hits": sum((row["referenceRank"] or 100) <= 3 for row in positive),
            "mrrAt6": round(fsum(1 / row["referenceRank"] for row in positive if row["referenceRank"])
                            / max(1, len(positive)), 4),
            "byType": by_type,
            "failedIds": [row["id"] for row in results if not row["correct"]],
            "cases": results,
        }
    return totals


def markdown(result):
    output = ["# 真实项目资料固定题评测", "",
              "同一批项目文档、分段、版本范围和回答规则。只替换检索排序。",
              "题集为本地开发回归用，答案以标注片段和版本为准。", ""]
    for name, label in (("baseline", "FTS5 BM25"), ("hybrid", "FTS5 加权重排")):
        score = result[name]
        output.extend([f"## {label}", "",
                       f"- 总通过 {score['correct']}/{score['questions']}",
                       f"- 命中标注答句和正确版本 {score['answersCorrect']}/{score['answerCases']}",
                       f"- 证据不足时正确拒答 {score['abstentionsCorrect']}/{score['abstainCases']}",
                       f"- 正例原文前三命中 {score['citationRecallAt3Hits']}/{score['answerCases']}",
                       f"- MRR@6 {score['mrrAt6']}", "",
                       "| 题型 | 通过 |", "| --- | --- |"])
        for kind, group in score["byType"].items():
            output.append(f"| {kind} | {group['correct']}/{group['questions']} |")
        output.append("")
        for item in score["cases"]:
            state = "通过" if item["correct"] else "未通过"
            rank = item["referenceRank"]
            output.extend([f"### {item['id']} · {state}", "",
                           f"问题：{item['question']}",
                           f"预期：{item['expected']}。实测：{item['observed']}。",
                           f"标注原文名次：{rank if rank is not None else '无'}。"])
            if item["expectedExcerpt"]:
                output.append(f"标注片段：{item['expectedExcerpt']}")
            for claim in item["claims"]:
                output.append("实测摘录：" + claim["text"].replace("\n", " "))
            output.append("")
    return "\n".join(output)
