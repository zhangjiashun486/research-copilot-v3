from pathlib import Path
import unittest

from research_v3.generation_eval import (
    DEFAULT_DATASET, RetryingGenerator, dataset_digest, grade_rubric, load_dataset,
    run_generation_eval, select_cases,
)
from research_v3.text import ResearchError


GOOD_TEXT = "缓存把显著结果从三成提高到五成。"


def rubric(term="五成", evidence="五成"):
    return [{"id": "finding", "label": "给出关键发现", "allOf": [[term]], "evidenceAny": [evidence]}]


class FakeGenerator:
    """A deterministic generator exposing both single-pass and map-reduce paths."""

    instances = []

    def __init__(self):
        self.calls = 0
        self.map_calls = 0
        self.reduce_calls = 0
        self.histories = []
        self.usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        self.instances.append(self)

    def __call__(self, mode, question, sources, history=()):
        self.calls += 1
        self.histories.append(list(history))
        if "上市" in question:
            return {"decision": "abstain", "reason": "insufficient_evidence"}
        return {"decision": "answer", "claims": [{"text": GOOD_TEXT, "refs": ["P1"]}]}

    def map_chunk(self, mode, question, sources, history=()):
        self.map_calls += 1
        self.histories.append(list(history))
        return {"decision": "notes", "notes": [{"text": "分块记录实验观察。", "refs": ["P1"]}]}

    def reduce_notes(self, mode, question, notes, history=()):
        self.reduce_calls += 1
        self.histories.append(list(history))
        return {"decision": "answer",
                "claims": [{"text": "综合发现实验观察一致。", "refs": ["N1"]}]}


class DatasetTest(unittest.TestCase):
    def test_frozen_dataset_is_valid_and_covers_all_paths(self):
        dataset = load_dataset()
        self.assertEqual((29, 122), (len(dataset["documents"]), len(dataset["cases"])))
        self.assertEqual(
            {"standard": 80, "dialogue": 6, "versioned": 24, "long": 12},
            {suite: sum(case["suite"] == suite for case in dataset["cases"])
             for suite in ("standard", "dialogue", "versioned", "long")},
        )
        conversations = [case for case in dataset["cases"] if case["suite"] == "dialogue"]
        self.assertTrue(all(len(case["turns"]) == 2 for case in conversations))
        self.assertEqual(
            "ef4ced51209470f10feabbbc8f0c38dc5d6d821d75e02447bbc88a579011cade",
            dataset_digest(DEFAULT_DATASET),
        )
        self.assertEqual(2, dataset["schema"])
        sizes = []
        for case in dataset["cases"]:
            turns = case["turns"] if case["suite"] == "dialogue" else [case]
            sizes.extend(len(turn.get("rubric", [])) for turn in turns)
        self.assertEqual(331, sum(sizes))
        self.assertEqual(22, dataset["rubricAudit"]["splitSourceRules"])

    def test_selection_rejects_unknown_or_conflicting_arguments(self):
        dataset = load_dataset()
        chosen = select_cases(dataset, case_ids=["exp-rapeseed-dawn-dialogue"])
        self.assertEqual(["exp-rapeseed-dawn-dialogue"], [case["id"] for case in chosen])
        self.assertEqual(3, len(select_cases(dataset, limit=3)))
        with self.assertRaisesRegex(ResearchError, "没有这些案例"):
            select_cases(dataset, case_ids=["not-a-real-case"])
        with self.assertRaisesRegex(ResearchError, "不能同时使用"):
            select_cases(dataset, limit=1, case_ids=["exp-rapeseed-dawn-dialogue"])
        with self.assertRaisesRegex(ResearchError, "正整数"):
            select_cases(dataset, limit=0)


class GradingAndRetryTest(unittest.TestCase):
    def test_rubric_requires_the_fact_and_evidence_in_the_same_claim(self):
        item = rubric()[0]
        good = {"claims": [{"text": GOOD_TEXT, "citations": [{"quote": "显著结果从三成提高到五成。"}]}]}
        self.assertEqual([{"id": "finding", "label": "给出关键发现", "covered": True, "grounded": True}],
                         grade_rubric(good, [item]))
        wrong_quote = {"claims": [{"text": GOOD_TEXT, "citations": [{"quote": "只介绍了实验方法。"}]}]}
        self.assertEqual([{"id": "finding", "label": "给出关键发现", "covered": True, "grounded": False}],
                         grade_rubric(wrong_quote, [item]))
        split = {"claims": [
            {"text": GOOD_TEXT, "citations": [{"quote": "只有背景介绍。"}]},
            {"text": "这是另一条只谈背景的结论。", "citations": [{"quote": "显著结果从三成提高到五成。"}]},
        ]}
        self.assertEqual([{"id": "finding", "label": "给出关键发现", "covered": True, "grounded": False}],
                         grade_rubric(split, [item]))
        synonyms = {**item, "evidenceAny": ["五成", "50%"]}
        no_evidence = {"claims": [{"text": GOOD_TEXT, "citations": []}]}
        self.assertFalse(grade_rubric(no_evidence, [synonyms])[0]["grounded"])

    def test_retrying_generator_retries_only_transport_failures(self):
        attempts = []
        def flaky(mode, question, sources):
            attempts.append(len(attempts) + 1)
            if len(attempts) < 3:
                raise ResearchError("temporary transport error", 502)
            return {"claims": []}

        wrapped = RetryingGenerator(flaky, retries=2, delay=0)
        self.assertEqual({"claims": []}, wrapped("summary", "问题", []))
        self.assertEqual((3, 2), (wrapped.api_calls, wrapped.retry_events))

        calls = []
        def forbidden(*args, **kwargs):
            calls.append(1)
            raise ResearchError("conflict", 409)

        with self.assertRaises(ResearchError) as caught:
            RetryingGenerator(forbidden, retries=3, delay=0)("summary", "问题", [])
        self.assertEqual(409, caught.exception.status)
        self.assertEqual(1, len(calls))

        def still_down(*args, **kwargs):
            raise ResearchError("still down", 502)

        with self.assertRaises(ResearchError):
            RetryingGenerator(still_down, retries=1, delay=0)("summary", "问题", [])
        with self.assertRaises(ValueError):
            RetryingGenerator(flaky, retries=-1, delay=0)


class RunnerTest(unittest.TestCase):
    def setUp(self):
        FakeGenerator.instances = []
        long_text = "# 长文\n\n" + "\n\n".join(
            f"第{index}段记录实验观察。" for index in range(305))
        self.dataset = {
            "schema": 1, "name": "合成小集", "description": "用于端到端测试的例子。",
            "documents": [
                {"key": "demo", "title": "实验记录", "revision": "v1", "filename": "demo.md",
                 "text": f"# 实验记录\n\n{GOOD_TEXT}\n\n第二段记录对照。"},
                {"key": "demo", "title": "实验记录", "revision": "v2", "filename": "demo.md",
                 "text": "# 实验记录\n\n第二版只写了另一项结果。"},
                {"key": "longdoc", "title": "长文记录", "revision": "v1", "filename": "long.md",
                 "text": long_text},
            ],
            "cases": [
                {"id": "demo-good", "suite": "standard", "group": "合成标准组", "mode": "summary",
                 "doc": "demo", "revision": "v1", "question": "总结实验的主要发现。",
                 "expected": "answered", "rubric": rubric()},
                {"id": "demo-abstain", "suite": "standard", "group": "合成标准组", "mode": "summary",
                 "doc": "demo", "revision": "v1", "question": "产品是否已经上市？",
                 "expected": "abstain", "rubric": []},
                {"id": "demo-dialogue", "suite": "dialogue", "group": "合成多轮组", "mode": "summary",
                 "doc": "demo", "revision": "v1",
                 "turns": [
                     {"question": "第一问总结实验的主要发现。", "expected": "answered", "rubric": rubric()},
                     {"question": "第二问请继续解释这个发现。", "expected": "answered", "rubric": rubric()},
                 ]},
                {"id": "long-case", "suite": "long", "group": "合成长文组", "mode": "summary",
                 "doc": "longdoc", "revision": "v1", "question": "总结这篇长文。",
                 "expected": "answered",
                 "rubric": [{"id": "finding", "label": "总结关键发现", "allOf": [["综合发现"]],
                 "evidenceAny": ["实验观察"]}]},
            ],
        }

    def test_all_paths_run_through_real_research_and_score(self):
        report = run_generation_eval(self.dataset, FakeGenerator, workers=1, retries=0)
        summary = report["summary"]
        self.assertEqual(5, summary["cases"])
        self.assertEqual(5, summary["strictPassed"])
        self.assertEqual(1.0, summary["passRate"])
        self.assertEqual(5, summary["wellFormed"])
        self.assertEqual(4, summary["positiveCases"])
        self.assertEqual(4, summary["positiveCitedFormatPassed"])
        self.assertEqual(4, summary["positiveStrictPassed"])
        self.assertEqual((1, 1), (summary["abstainCases"], summary["abstainCorrect"]))
        self.assertEqual((4, 4, 4), (summary["rubricItems"], summary["rubricCovered"],
                                    summary["rubricGrounded"]))
        self.assertEqual((4, 4), (summary["rubricCoveragePassed"], summary["rubricGroundingPassed"]))
        self.assertEqual((8, 0), (summary["apiCalls"], summary["retryEvents"]))
        self.assertEqual((40, 20, 60), (summary["promptTokens"], summary["completionTokens"],
                                         summary["totalTokens"]))
        self.assertEqual({"standard": 2, "dialogue": 2, "long": 1},
                         {key: value["cases"] for key, value in report["bySuite"].items()})
        self.assertEqual({"合成标准组": 2, "合成多轮组": 2, "合成长文组": 1},
                         {key: value["cases"] for key, value in report["byGroup"].items()})
        self.assertEqual({"conversations": 1, "allTurnsPassed": 1, "allTurnsWellFormed": 1},
                         report["dialogue"])

        rows = report["cases"]
        self.assertEqual(["demo-good", "demo-abstain", "demo-dialogue-t1", "demo-dialogue-t2", "long-case"],
                         [row["id"] for row in rows])
        self.assertEqual([1, 2], [row["turn"] for row in rows if "turn" in row])
        self.assertEqual("insufficient", rows[1]["observed"])
        self.assertEqual("chunked_map_reduce", rows[-1]["generation"]["strategy"])
        self.assertEqual((3, 3, 1), (rows[-1]["generation"]["chunks"],
                                     rows[-1]["generation"]["mapCalls"], rows[-1]["generation"]["reduceCalls"]))
        self.assertEqual("answered", rows[-1]["observed"])
        self.assertEqual("第0段记录实验观察。", rows[-1]["claims"][0]["citations"][0]["quote"])
        # 多轮第二问收到第一问的记录；案例使用自己的生成器实例。
        self.assertEqual(4, len(FakeGenerator.instances))
        dialogue = next(item for item in FakeGenerator.instances if item.calls == 2)
        self.assertEqual([], dialogue.histories[0])
        self.assertTrue(dialogue.histories[1])
        long_gen = next(item for item in FakeGenerator.instances if item.map_calls)
        self.assertEqual((3, 1), (long_gen.map_calls, long_gen.reduce_calls))
        for row in rows:
            self.assertNotIn("versionId", row)
            for ref in [ref for claim in row["claims"] for ref in claim["citations"]]:
                if row["docKey"] == "demo":
                    self.assertEqual("v1", ref["version"])
                    self.assertNotIn("第二版", ref["quote"])

    def test_worker_pool_preserves_case_and_turn_order(self):
        series = run_generation_eval(self.dataset, FakeGenerator, workers=4, retries=0)
        parallel = run_generation_eval(self.dataset, FakeGenerator, workers=4, retries=0)
        self.assertEqual([row["id"] for row in series["cases"]], [row["id"] for row in parallel["cases"]])
        self.assertEqual(series["summary"]["strictPassed"], parallel["summary"]["strictPassed"])
        with self.assertRaises(ResearchError):
            run_generation_eval(self.dataset, FakeGenerator, workers=0)
        with self.assertRaises(ResearchError):
            run_generation_eval(self.dataset, FakeGenerator, retries=11)


if __name__ == "__main__":
    unittest.main()
