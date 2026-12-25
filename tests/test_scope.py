"""Document identity, version selection and attribution across demo upgrades."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from research_v3.answers import Research
from research_v3.demo import ARTICLE_DEMO, REGRESSION_CORPUS
from research_v3.documents import Library
from research_v3.text import ResearchError



class ScopeTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.library = Library(Path(tmp.name) / "library.db")
        self.research = Research(self.library)

    def test_demo_projects_are_independent_even_without_version_numbers(self):
        self.library.seed(REGRESSION_CORPUS)
        for title, key in (("TapTap 游戏目录", "tap-catalog"), ("TapTap 口碑监测台", "tap-watch")):
            with self.subTest(title=title):
                rows = self.research.search.retrieve(title + "的导入数据")
                self.assertEqual({key}, {r["docKey"] for r in rows})
        for question in ("TapTap 口碑监测台 V2 有多少条标签关系？",
                         "TapTap 游戏目录 V3 的评分下降阈值是多少？"):
            self.assertEqual([], self.research.ask(question)["evidence"])

    def test_chinese_title_component_also_respects_ownership(self):
        self.library.seed(REGRESSION_CORPUS)
        self.assertEqual([], self.research.search.retrieve("游戏目录 V3 的评分下降阈值是多少？"))
        self.assertEqual([], self.research.search.retrieve("口碑监测台 V2 有多少条标签关系？"))

    def test_real_history_default_explicit_and_pinned_conflict(self):
        for label, seconds in (("v1", 15), ("v2", 30)):
            current = self.library.ingest("sync", "同步手册", label, "sync.md",
                                          f"同步任务超时设置为 {seconds} 秒。".encode())
        search = self.research.search
        self.assertEqual("v2", search.retrieve("同步手册的超时设置")[0]["version"])
        self.assertEqual("v1", search.retrieve("同步手册 V1 的超时设置")[0]["version"])
        self.assertEqual([], search.retrieve("同步手册 V1 的超时设置", [current["id"]]))
        self.assertEqual([], search.retrieve("同步手册 V4 的超时设置"))
        explicit = self.research.ask("同步手册旧版本 V1 的同步任务超时设置是多少秒？")
        self.assertEqual("answered", explicit["status"])
        self.assertIn("15 秒", explicit["claims"][0]["text"])
        ambiguous = self.research.ask("同步手册旧版本的同步任务超时设置是多少秒？")
        self.assertEqual("insufficient", ambiguous["status"])

    def test_replay_rule_cannot_borrow_an_unrelated_operations_result(self):
        self.library.seed(REGRESSION_CORPUS)
        for question in ("支付系统重试扣费，返回首次状态还是当前状态？",
                         "上传失败后重试，返回首次状态还是当前状态？"):
            with self.subTest(question=question):
                result = self.research.ask(question)
                self.assertEqual("insufficient", result["status"])
                self.assertFalse(result["claims"])

    def test_shared_brand_does_not_match_a_different_project(self):
        self.library.seed(REGRESSION_CORPUS)
        rows = self.research.search.retrieve("TapTap V2 的预约超时是多少秒？")
        self.assertTrue(rows)
        self.assertEqual({"tap-catalog"}, {row["docKey"] for row in rows})

    def test_different_input_cannot_prove_same_input_replay(self):
        data = "同键不同输入返回首次响应。当前状态通过 GET 取得。".encode()
        self.library.ingest("export", "数据导出服务", "v1", "export.md", data)
        result = self.research.ask("数据导出服务同键同输入重试，返回首次结果还是当前状态？")
        self.assertEqual("insufficient", result["status"])

    def test_replay_generalizes_to_a_different_service(self):
        self.library.ingest("export", "数据导出服务", "v1", "export.md",
                            "同键同输入返回第一次的处理结果。当前状态通过查询接口取得。".encode())
        result = self.research.ask("数据导出服务重试，返回首次结果还是当前状态？")
        self.assertEqual("answered", result["status"])

    def test_conflict_at_new_key_preserves_both_references(self):
        old = self.legacy_catalog()
        mine = self.library.ingest("tap-catalog", "用户目录", "v1", "mine.md", b"private catalog text")
        before = self.library.documents()
        with self.assertRaises(ResearchError) as error:
            self.library.seed(REGRESSION_CORPUS)
        self.assertEqual(409, error.exception.status)
        self.assertEqual(before, self.library.documents())
        self.assertEqual("tap-watch", self.library.passage(old + "-1")["docKey"])
        self.assertEqual("tap-catalog", self.library.passage(mine["id"] + "-1")["docKey"])

    def test_article_demo_default_history_and_unsupported_question(self):
        self.library.seed(ARTICLE_DEMO)
        self.assertEqual(1, self.library.overview()["documents"])
        current = self.research.ask("缓存实验的样本量是多少次请求？")
        old = self.research.ask("缓存实验 V1 的样本量是多少次请求？")
        for reply, version, count in ((current, "v2", "500"), (old, "v1", "100")):
            self.assertEqual("answered", reply["status"])
            ref = reply["claims"][0]["citations"][0]
            self.assertEqual(version, ref["version"])
            self.assertIn(count, ref["quote"])
            self.assertIn(ref["quote"], self.library.passage(ref["id"])["text"])
        negative = self.research.ask("缓存实验使用了什么型号的处理器？")
        self.assertEqual("insufficient", negative["status"])

    def legacy_catalog(self):
        name = "taptap-catalog-v2.md"
        record = self.library.ingest("tap-watch", "TapTap 游戏目录与行为分析", "v2",
                                     name, (REGRESSION_CORPUS / name).read_bytes())
        return record["id"]

    def test_reseed_preserves_legacy_ids_and_newer_user_revision(self):
        old = self.legacy_catalog()
        before = self.library.passage(old + "-1")
        name = "game-watch-v3.md"
        # Recreate the normal order: demo v3 then a later local upload.
        self.library.ingest("tap-watch", "TapTap 口碑监测台", "v3", name, (REGRESSION_CORPUS / name).read_bytes())
        user = self.library.ingest("tap-watch", "最新监测说明", "v5", "watch.md", "更新后的监测配置。".encode())
        first = self.library.seed(REGRESSION_CORPUS)
        self.assertEqual(first, self.library.seed(REGRESSION_CORPUS))
        self.assertEqual({**before, "docKey": "tap-catalog"}, self.library.passage(old + "-1"))
        active = {d["key"]: v["id"] for d in self.library.documents() for v in d["versions"] if v["active"]}
        self.assertEqual(old, active["tap-catalog"])
        self.assertEqual(user["id"], active["tap-watch"])
        self.assertEqual("tap-catalog", self.research.search.retrieve("游戏目录", [old])[0]["docKey"])

    def test_reseed_rolls_back_on_conflicting_source(self):
        old = self.legacy_catalog()
        self.library.ingest("retail-pipeline", "我的数据", "v2", "mine.txt", b"local test data")
        before = self.library.documents()
        with self.assertRaises(ResearchError):
            self.library.seed(REGRESSION_CORPUS)
        self.assertEqual(before, self.library.documents())
        self.assertEqual("tap-watch", self.library.passage(old + "-1")["docKey"])

    def test_unrelated_user_file_is_not_moved(self):
        mine = self.library.ingest("tap-watch", "我的文档", "v2", "mine.txt", b"local test data")
        self.library.seed(REGRESSION_CORPUS)
        self.assertEqual("tap-watch", self.library.passage(mine["id"] + "-1")["docKey"])
        self.assertIn("tap-catalog", {d["key"] for d in self.library.documents()})
