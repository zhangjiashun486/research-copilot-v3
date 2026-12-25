from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from research_v3.answers import Research
from research_v3.documents import Library
from research_v3.generation import history_payload
from research_v3.text import ResearchError


class DialogueTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.library = Library(Path(tmp.name) / "dialogue.sqlite3")
        self.article = self.library.ingest(
            "cache", "缓存实验", "v1", "cache.md",
            "# 缓存实验\n\n缓存实验的项目代号为青龙七号，最多重复三次请求。\n\n"
            "实验在清晨启动并记录命中率。".encode())

    def test_create_list_get_and_validation(self):
        store = Research(self.library).conversations
        created = store.create()
        self.assertEqual("新对话", created["title"])
        self.assertIsNone(created["versionId"])
        self.assertEqual([], created["turns"])
        self.assertEqual(created["id"], store.get(created["id"])["id"])
        self.assertEqual([created["id"]], [item["id"] for item in store.list()])
        self.assertEqual(0, store.list()[0]["turnCount"])
        bound = store.create(self.article["id"])
        self.assertEqual(self.article["id"], bound["versionId"])
        for bad in ("", "../x", "A" * 32, "0" * 32):
            with self.subTest(bad=bad), self.assertRaises(ResearchError) as caught:
                store.get(bad)
            self.assertEqual(404, caught.exception.status)
        with self.assertRaises(ResearchError) as caught:
            store.create("missing")
        self.assertEqual(404, caught.exception.status)

    def test_cloud_follow_up_passes_bounded_history_and_reuses_bound_version(self):
        calls = []

        def generate(mode, question, sources, history=()):
            calls.append((mode, question, [item["id"] for item in sources], list(history)))
            return {"decision": "answer",
                    "claims": [{"text": "缓存实验最多重复三次请求。", "refs": ["P1"]}]}

        research = Research(self.library, generator=generate)
        conversation = research.conversations.create()
        first = research.ask("总结缓存实验", mode="summary", conversation_id=conversation["id"])
        self.assertEqual("answered", first["status"])
        self.assertEqual(conversation["id"], first["conversationId"])
        self.assertEqual(self.article["id"], first["versionId"])
        self.assertEqual([], calls[0][3])

        second = research.ask("那它重复几次？", mode="explain", conversation_id=conversation["id"])
        self.assertEqual("answered", second["status"])
        self.assertNotEqual(first["turnId"], second["turnId"])
        self.assertEqual(calls[0][2], calls[1][2])
        self.assertEqual(2, len(calls[1][2]))
        self.assertEqual(1, len(calls[1][3]))
        self.assertEqual("总结缓存实验", calls[1][3][0]["question"])
        self.assertEqual("缓存实验最多重复三次请求。", calls[1][3][0]["claims"][0]["text"])
        detail = research.conversations.get(conversation["id"])
        self.assertEqual("总结缓存实验", detail["title"])
        self.assertEqual(2, len(detail["turns"]))
        self.assertEqual([first["turnId"], second["turnId"]],
                         [turn["id"] for turn in detail["turns"]])
        self.assertEqual(2, research.conversations.list()[0]["turnCount"])

    def test_conversation_refuses_to_switch_versions(self):
        other = self.library.ingest("other", "预约系统", "v1", "booking.md",
                                    "预约系统按顺序发号。".encode())
        research = Research(self.library, generator=lambda *args: {
            "decision": "abstain", "reason": "insufficient_evidence"})
        conversation = research.conversations.create(self.article["id"])
        with self.assertRaises(ResearchError) as caught:
            research.ask("总结", mode="summary", version_ids=[other["id"]],
                         conversation_id=conversation["id"])
        self.assertEqual(409, caught.exception.status)
        self.assertEqual(0, len(research.conversations.get(conversation["id"])["turns"]))
        result = research.ask("总结", mode="summary", version_ids=[self.article["id"]],
                              conversation_id=conversation["id"])
        self.assertEqual(conversation["id"], result["conversationId"])

    def test_offline_follow_up_uses_previous_answered_question_and_records_both(self):
        research = Research(self.library)
        conversation = research.conversations.create()
        first = research.ask("缓存实验的项目代号是什么？", conversation_id=conversation["id"])
        self.assertEqual("answered", first["status"])
        self.assertIn("青龙七号", first["claims"][0]["text"])
        self.assertEqual(self.article["id"], first["versionId"])
        second = research.ask("它最多重复三次什么请求？", conversation_id=conversation["id"])
        self.assertEqual("answered", second["status"])
        self.assertIn("三次", second["claims"][0]["text"])
        self.assertEqual("它最多重复三次什么请求？", second["question"])
        detail = research.conversations.get(conversation["id"])
        self.assertEqual(2, len(detail["turns"]))
        self.assertEqual(self.article["id"], detail["versionId"])
        self.assertEqual("answered", detail["turns"][1]["result"]["status"])

    def test_offline_explicit_follow_up_is_not_diluted_by_previous_question(self):
        article = Path(__file__).resolve().parents[1] / "article_demo" / "cache-study-v2.md"
        self.library.ingest("cache", "缓存实验", "v2", article.name, article.read_bytes())
        research = Research(self.library)
        conversation = research.conversations.create()
        first = research.ask("缓存实验的样本量是多少次请求？", conversation_id=conversation["id"])
        self.assertEqual("answered", first["status"])
        second = research.ask("为什么要把首次访问单独统计？", conversation_id=conversation["id"])
        self.assertEqual("answered", second["status"])
        self.assertIn("把首次访问单独统计", second["claims"][0]["text"])
        self.assertEqual("v2", second["claims"][0]["citations"][0]["version"])
        detail = research.conversations.get(conversation["id"])
        self.assertEqual(["answered", "answered"], [turn["result"]["status"] for turn in detail["turns"]])

    def test_unknown_conversation_is_rejected_before_answering(self):
        research = Research(self.library)
        with self.assertRaises(ResearchError) as caught:
            research.ask("缓存实验的项目代号是什么？", conversation_id="0" * 32)
        self.assertEqual(404, caught.exception.status)


class HistoryPayloadTest(unittest.TestCase):
    def test_keeps_only_recent_answered_turns_and_honors_char_budget(self):
        history = [
            {"status": "rejected", "question": "失败的", "claims": [{"text": "不能进入历史"}]},
            {"status": "answered", "question": "问题一", "mode": "summary",
             "claims": [{"text": "答" * 1000}]},
            {"status": "answered", "question": "问题二", "mode": "explain",
             "claims": [{"text": "答" * 2000}]},
            {"status": "answered", "question": "问题三", "mode": "synthesis",
             "claims": [{"text": "答" * 2000}]},
            {"status": "answered", "question": "问题四", "mode": "summary",
             "claims": [{"text": "答" * 2000}]},
        ]
        kept = history_payload(history)
        self.assertEqual(["问题二", "问题三", "问题四"], [turn["question"] for turn in kept])
        self.assertLessEqual(sum(len(turn["question"]) + len(turn["answer"]) for turn in kept), 3200)
        self.assertTrue(all(turn["answer"] for turn in kept))
        self.assertEqual([], history_payload(None))
        self.assertEqual([], history_payload([{"status": "answered", "claims": []}]))


if __name__ == "__main__":
    unittest.main()
