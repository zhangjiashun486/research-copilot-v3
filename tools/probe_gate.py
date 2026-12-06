"""一次性实验：不同相关度门槛 × 取用策略 × 数量题规则，在 32 题上跑一遍。

不改动任何生产默认值：所有门槛都在内存里改，跑完即恢复。
用法：python -X utf8 -B tools/probe_gate.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import research_v3.search as search_module
from research_v3.answers import Research
from research_v3.documents import Library

WORK = ROOT / ".runtime" / "probe.sqlite3"
if WORK.exists():
    WORK.unlink()

library = Library(WORK)
library.seed(ROOT / "demo_corpus")
questions = json.loads((ROOT / "benchmarks" / "questions-v2.json").read_text(encoding="utf-8-sig"))["questions"]
index = {(doc["key"], version["version"]): version["id"]
         for doc in library.documents() for version in doc["versions"]}

LIMIT_WORDS = ("最多", "上限", "封顶", "不超过", "超过", "limit", "cap")


def has_limit(text):
    lowered = text.casefold()
    return any(word in lowered for word in LIMIT_WORDS)


def score(gate, limit_rule):
    rows = []
    for item in questions:
        only = item.get("only")
        selected = [index[entry["key"], entry["version"]] for entry in only] if only else None
        report = Research(library).ask(item["question"], version_ids=selected, gate=gate)
        if limit_rule and has_limit(item["question"]) and report["status"] == "answered":
            quote = report["claims"][0]["text"] if report["claims"] else ""
            if not has_limit(quote):
                report = {**report, "status": "insufficient"}
        if item["expected"] == "answer":
            def located(ref):
                return (not item.get("document") or item["document"] == ref["docKey"]) and (
                    not item.get("version") or item["version"] == ref["version"])
            correct = any(item["contains"] in claim["text"] and any(located(ref) for ref in claim["citations"])
                          for claim in report["claims"])
        else:
            correct = report["status"] == "insufficient"
        rows.append((item["id"], item["expected"], correct))
    positive = [row for row in rows if row[1] == "answer"]
    negative = [row for row in rows if row[1] == "abstain"]
    return {
        "correct": sum(row[2] for row in rows), "total": len(rows),
        "pos": sum(row[2] for row in positive), "posTotal": len(positive),
        "neg": sum(row[2] for row in negative), "negTotal": len(negative),
        "failed": [row[0] for row in rows if not row[2]],
    }


def run(label, body, matched, run_body, focus, gate, limit_rule):
    search_module.BODY_SHARE_MIN = body
    search_module.MATCHED_SHARE_MIN = matched
    search_module.RUN_BODY_MIN = run_body
    search_module.FOCUS_MATCHED_MIN = focus
    result = score(gate, limit_rule)
    print(f"{label:<34} {result['correct']:>2}/{result['total']:<3} "
          f"正例 {result['pos']:>2}/{result['posTotal']:<2} 负例 {result['neg']:>2}/{result['negTotal']:<2} "
          f"失败 {','.join(result['failed'])}")
    return result


print("配置                                 总通过   正例        负例        失败题")
print("-" * 130)
run("现状 0.35/0.45/0.28 · 只看第1名", 0.35, 0.45, 0.28, 0.34, "top1", False)
run("现状 · 看前3名", 0.35, 0.45, 0.28, 0.34, "top3", False)
run("现状 · 前3名+上限规则", 0.35, 0.45, 0.28, 0.34, "top3", True)
run("现状 · 只看第1名+上限规则", 0.35, 0.45, 0.28, 0.34, "top1", True)
for body in (0.32, 0.30, 0.28, 0.26):
    matched = round(body + 0.10, 2)
    run_body = round(body - 0.07, 2)
    focus = round(body - 0.01, 2)
    run(f"放宽 {body}/{matched}/{run_body} · 只看第1名", body, matched, run_body, focus, "top1", False)
    run(f"放宽 {body}/{matched}/{run_body} · 看前3名", body, matched, run_body, focus, "top3", False)
    run(f"放宽 {body}/{matched}/{run_body} · 前3名+上限规则", body, matched, run_body, focus, "top3", True)

print()
print("=== 两道答不出的题，前三名的分项（默认门槛） ===")
search_module.BODY_SHARE_MIN = 0.35
search_module.MATCHED_SHARE_MIN = 0.45
search_module.RUN_BODY_MIN = 0.28
search_module.FOCUS_MATCHED_MIN = 0.34
answer = Research(library)
for key in ("trip-replay-old-state", "retail-batch-id", "tap-import-file-changed"):
    row = next(item for item in questions if item["id"] == key)
    found = answer.search.retrieve(row["question"], None, "hybrid")
    print(f"\n{key}: {row['question']}")
    for rank, item in enumerate(found[:3], 1):
        print(f"  {rank} body={item['_bodyShare']} matched={item['_matchedShare']} "
              f"run={item['_run']} focus={item['_focusHits']} rel={item['_relevant']} {item['location']}")

WORK.unlink()
