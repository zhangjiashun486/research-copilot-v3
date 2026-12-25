from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from research_v3.answers import Research
from research_v3.demo import ARTICLE_DEMO
from research_v3.documents import Library
from research_v3.text import ResearchError


class GenerationTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.library = Library(Path(tmp.name) / "personal.db")
        self.library.seed(ARTICLE_DEMO)

    def test_summary_uses_only_the_requested_revision(self):
        def generate(mode, question, sources):
            self.assertEqual(3, len(sources))
            self.assertEqual({"v1"}, {s["version"] for s in sources})
            return {"decision": "answer", "claims": [{"text": "初稿用一百次请求测量。", "refs": ["P2"]}]}

        reply = Research(self.library, generator=generate).ask("总结缓存实验 V1", mode="summary")
        ref = reply["claims"][0]["citations"][0]
        self.assertIn("100 次", ref["quote"])
        self.assertEqual(self.library.passage(ref["id"])["text"], ref["quote"])

    def test_scope_and_offline_request(self):
        other = self.library.ingest("private", "私人文档", "v1", "notes.txt", b"private material")
        research = Research(self.library, generator=lambda *args: self.fail("unexpected cloud request"))
        with self.assertRaises(ResearchError):
            research.ask("请总结全文", mode="summary")
        result = research.ask("解释缓存实验 V2", mode="explain", version_ids=[other["id"]])
        self.assertFalse(result["modelInvoked"])
        self.assertFalse(research.ask("缓存实验的样本量是多少次请求？", mode="extract")["modelInvoked"])

    def test_bad_refs_and_single_segment_synthesis(self):
        for refs in ([], ["P77"], ["P1", "P1"], [42], ["P1"]):
            def generate(*args):
                return {"decision": "answer", "claims": [{"text": "测试", "refs": refs}]}
            result = Research(self.library, generator=generate).ask("综合分析", mode="synthesis")
            self.assertEqual("rejected", result["status"])
            self.assertFalse(result["claims"])

    def test_synthesis_links_two_distinct_segments(self):
        def generate(*args):
            return {"decision": "answer",
                    "claims": [{"text": "结合方法和局限。", "refs": ["P2", "P4"]}]}
        result = Research(self.library, generator=generate).ask("分析实验局限", mode="synthesis")
        self.assertEqual(2, len(result["claims"][0]["citations"]))

    def test_explicit_abstention_is_not_a_claim_or_an_evidence_error(self):
        result = Research(
            self.library,
            generator=lambda *args: {"decision": "abstain", "reason": "out_of_scope"},
        ).ask("总结缓存实验 V1", mode="summary")
        self.assertEqual(("insufficient", "abstain", "out_of_scope"),
                         (result["status"], result["decision"], result["abstainReason"]))
        self.assertEqual([], result["claims"])
        self.assertNotIn("failureKind", result)
        self.assertIn("明确拒答", result["reason"])

    def test_legacy_empty_claims_are_rejected_as_protocol_not_abstention(self):
        result = Research(self.library, generator=lambda *args: {"claims": []}).ask(
            "总结缓存实验 V1", mode="summary")
        self.assertEqual(("rejected", "invalid", "protocol"),
                         (result["status"], result["decision"], result["failureKind"]))
        self.assertIn("decision", result["validationError"])
        self.assertEqual([], result["claims"])

    def test_answer_with_bad_evidence_is_distinct_from_protocol_error(self):
        result = Research(
            self.library,
            generator=lambda *args: {"decision": "answer",
                                     "claims": [{"text": "无依据", "refs": ["P77"]}]},
        ).ask("总结缓存实验 V1", mode="summary")
        self.assertEqual(("rejected", "invalid", "evidence"),
                         (result["status"], result["decision"], result["failureKind"]))
