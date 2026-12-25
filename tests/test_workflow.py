import concurrent.futures
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from research_v3.text import terms

from research_v3.answers import Research
from research_v3.documents import Library, ResearchError
from research_v3.local_model import LocalModel


class DocumentWorkflowTest(unittest.TestCase):
    def test_space_splits_the_search_words(self):
        self.assertEqual(terms("今天 天气"), ["今天", "天气"])

    def setUp(self):
        self.root = TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.library = Library(Path(self.root.name) / "research.sqlite3")

    def add(self, revision, body, key="catalog", title="游戏目录", filename="notes.md"):
        return self.library.ingest(key, title, revision, filename, body.encode("utf-8"))

    def test_versions_are_atomic_immutable_and_pinnable(self):
        v1 = self.add("v1", "# 快照导入\n\n快照导入每次最多处理 100 条数据。\n")
        v2 = self.add("v2", "# 快照导入\n\n快照导入每次最多处理 300 条数据。\n")
        replay = self.add("v1", "# 快照导入\n\n快照导入每次最多处理 100 条数据。\n")
        self.assertTrue(replay["reused"])
        self.assertFalse(replay["active"])
        self.assertEqual(v1["id"], replay["id"])
        with self.assertRaisesRegex(ResearchError, "同名版本"):
            self.add("v1", "# 快照导入\n\n改写了原文件。")
        self.assertEqual(v2["id"], self.library.documents()[0]["versions"][0]["id"])
        research = Research(self.library)
        current = research.ask("快照导入每次最多处理多少条数据？")
        old = research.ask("快照导入每次最多处理多少条数据？", version_ids=[v1["id"]])
        self.assertIn("300 条", current["claims"][0]["text"])
        self.assertIn("100 条", old["claims"][0]["text"])
        self.assertEqual("v1", old["claims"][0]["citations"][0]["version"])

    def test_original_passage_has_location_and_digest(self):
        text = "# 故障恢复\r\n\r\n原始快照可安全重试。\r\n"
        record = self.add("v3", text)
        reply = Research(self.library).ask("原始快照能否安全重试？")
        ref = reply["claims"][0]["citations"][0]
        original = self.library.passage(ref["id"])
        self.assertEqual("第 3 行", original["location"])
        self.assertIn(ref["quote"], original["text"])
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), original["sha256"])
        self.assertEqual(record["sha256"], original["sha256"])

    def test_irrelevant_question_does_not_call_local_model(self):
        self.add("v3", "# 数据库\n\n使用 MySQL 保存快照导入批次。")
        def never(question, evidence):
            self.fail("unsupported query should skip model")
        result = Research(self.library, never).ask("关岛本周的台风路径在哪里？", mode="model")
        self.assertEqual("insufficient", result["status"])
        self.assertEqual([], result["claims"])
        self.assertFalse(result["modelInvoked"])

    def test_model_can_select_a_verbatim_excerpt(self):
        self.add("v3", "# 重试\n\n重复导入返回原批次。")
        def draft(question, evidence):
            return {"claims": [{"text": evidence[0]["text"],
                 "citations": [{"id": evidence[0]["id"], "quote": evidence[0]["text"]}]}]}
        result = Research(self.library, draft).ask("重复导入返回什么批次？", mode="model")
        self.assertEqual("answered", result["status"])
        self.assertTrue(result["modelInvoked"])
        self.assertIn("返回原批次", result["claims"][0]["text"])

    def test_model_cannot_forge_sources_or_rewrite_claims(self):
        self.add("v3", "# 重试\n\n重复导入返回原批次。")
        for issue in ("foreign", "quote", "claim"):
            def draft(question, evidence):
                quote = evidence[0]["text"]
                return {"claims": [{"text": "重复导入会重复告警。" if issue == "claim" else quote,
                     "citations": [{"id": "foreign" if issue == "foreign" else evidence[0]["id"],
                                    "quote": "输入替换后的引文。" if issue == "quote" else quote}]}]}
            with self.subTest(issue=issue):
                result = Research(self.library, draft).ask("重复导入返回什么批次？", mode="model")
                self.assertEqual("rejected", result["status"])
                self.assertEqual([], result["claims"])

    def test_invalid_indexing_leaves_existing_active_revision(self):
        original = self.add("v1", "# 数据版本\n\n快照导入成功。")
        with self.assertRaises(ResearchError):
            self.library.ingest("catalog", "游戏目录", "bad", "notes.md", b"\xffinvalid")
        docs = self.library.documents()
        self.assertEqual(1, len(docs[0]["versions"]))
        self.assertEqual(original["id"], docs[0]["versions"][0]["id"])

    def test_concurrent_equal_imports_return_one_version_and_one_index(self):
        def write(_):
            return self.add("v1", "# 快照导入\n\n重复提交会复用任务记录。")
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            outputs = list(pool.map(write, range(8)))
        self.assertEqual(1, len({item["id"] for item in outputs}))
        self.assertEqual(1, sum(not item["reused"] for item in outputs))
        self.assertEqual(1, self.library.overview()["passages"])

    def test_invalid_version_is_rejected_not_broadened(self):
        self.add("v3", "# 快照\n\n最新观察值由时间决定。")
        with self.assertRaisesRegex(ResearchError, "版本"):
            Research(self.library).ask("最新观察值由什么决定？", version_ids=["missing"])
        with self.assertRaisesRegex(ResearchError, "版本"):
            Research(self.library).ask("????", version_ids=["missing"])

    def test_explicit_old_revision_never_borrows_the_current_count(self):
        self.add("v2", "# 运行\n\n使用 MySQL 保存快照导入批次。")
        self.add("v3", "# 测试\n\n游戏目录实测通过 11 项 MySQL 集成测试。")
        self.add("v2", "# 测试\n\n预约系统实测通过 13 项 MySQL 集成测试。", key="booking", title="预约系统")
        report = Research(self.library).ask("游戏目录 V2 实测通过了多少项 MySQL 集成测试？")
        self.assertEqual("insufficient", report["status"])
        self.assertEqual([], report["claims"])

    def test_named_old_revision_is_searched_instead_of_current(self):
        self.add("v2", "# 导入\n\n读取期间文件变化时整批回滚。", key="taptap", title="TapTap 目录")
        self.add("v3", "# 导入\n\n读取期间文件变化时跳过坏行。", key="taptap", title="TapTap 目录")
        report = Research(self.library).ask("TapTap 目录 V2 导入读取期间文件变化怎么处理？")
        self.assertEqual("answered", report["status"])
        self.assertIn("整批回滚", report["claims"][0]["text"])

    def test_quantity_gate_does_not_treat_a_version_as_an_answer(self):
        self.add("v2", "# Restore\n\nSnapshot import retry count is unspecified. Service version 2 runs on a separate host.")
        report = Research(self.library).ask("How many snapshot import retry attempts are there in v2?")
        self.assertEqual("insufficient", report["status"])

    def test_retention_cap_requires_a_bound_and_the_requested_unit(self):
        question = "隔离记录最多保留多少条？"
        self.add("v1", "# 统计\n\n本次保留 135080 条隔离记录。隔离记录的报告最多保留四位小数。")
        research = Research(self.library)
        self.assertEqual("insufficient", research.ask(question)["status"])

        self.add("v2", "# 配置\n\n隔离记录最多保留 100 条，超出后只保留汇总。")
        report = research.ask(question)
        self.assertEqual("answered", report["status"])
        self.assertIn("最多保留 100 条", report["claims"][0]["text"])

    def test_replay_question_requires_the_result_and_query_path(self):
        question = "预约系统 V2 重放占座时，得到第一次的结果还是最新状态？"
        cases = (
            ("沿用原键并提供相同参数会返回首次响应。查询接口可读取当前状态。", "answered"),
            ("沿用原键并提供相同参数可以安全重试。查询接口可读取当前状态。", "insufficient"),
            ("同键同输入不会返回首次响应。查询接口可读取当前状态。", "insufficient"),
            ("同键同输入返回首次响应。另一个系统的查询接口可以读取当前状态。", "insufficient"),
        )
        for body, status in cases:
            with self.subTest(body=body), TemporaryDirectory() as directory:
                library = Library(Path(directory) / "test.sqlite3")
                library.ingest("booking", "预约系统", "v2", "rules.md", body.encode())
                report = Research(library).ask(question)
                self.assertEqual(status, report["status"])
                if status == "answered":
                    self.assertEqual(body, report["claims"][0]["citations"][0]["quote"])

    def test_identifier_origin_requires_a_construction_or_source(self):
        question = "文件导入 V2 的任务 ID 从哪来？"
        cases = (
            ("任务 ID 由数据库序列分配。数据导入后可查看处理状态。", "answered"),
            ("任务 ID 是可在 SHA-256 校验结束后查询的字段。", "insufficient"),
            ("两次导入的任务 ID 相同，源文件没有变化。", "insufficient"),
            ("文件 ID 由数据库序列分配。任务 ID 可在报告中查询。", "insufficient"),
            ("任务 ID 不是文件内容的 SHA-256。", "insufficient"),
            ("子任务 ID 由数据库序列分配。任务 ID 作为父级字段保存。", "insufficient"),
        )
        for body, status in cases:
            with self.subTest(body=body), TemporaryDirectory() as directory:
                library = Library(Path(directory) / "test.sqlite3")
                library.ingest("ingest", "文件导入", "v2", "rules.md", body.encode())
                report = Research(library).ask(question)
                self.assertEqual(status, report["status"])
                if status == "answered":
                    self.assertEqual(body, report["claims"][0]["citations"][0]["quote"])

    def test_model_only_receives_verified_identifier_origin(self):
        source = "任务 ID 由数据库序列分配。"
        self.add("v2", "# 文件导入\n\n任务 ID 是可查询的字段。\n\n" + source, title="文件导入")

        def draft(question, evidence):
            self.assertEqual([source], [quote for item in evidence for quote in item["quoteOptions"]])
            return {"claims": [{"text": source, "citations": [
                {"id": evidence[0]["id"], "quote": source}]}]}

        reply = Research(self.library, draft).ask("文件导入 V2 的任务 ID 如何生成？", mode="model")
        self.assertEqual("answered", reply["status"])
        self.assertTrue(reply["modelInvoked"])


    def test_site_question_does_not_return_a_simulated_offline_measurement(self):
        self.add("v3", "# 回放\n\n- 第二批为模拟变化。游戏 100289 的评分从 8.9 降到 8.1。")
        report = Research(self.library).ask("TapTap 源站上游戏 100289 的评分是多少？")
        self.assertEqual("insufficient", report["status"])
        reply = Research(self.library).ask("第二批模拟变化的游戏 100289 评分是多少？")
        self.assertEqual("answered", reply["status"])
        self.assertIn("第二批为模拟变化", reply["claims"][0]["text"])

    def test_model_cannot_strip_the_conditions_of_a_source_paragraph(self):
        self.add("v3", "# Retry\n\nUnder export errors retry is explicitly disabled; under import errors retry is allowed.")
        def draft(question, evidence):
            return {"claims": [{"text": "retry is allowed", "citations": [
                {"id": evidence[0]["id"], "quote": "retry is allowed"}]}]}
        reply = Research(self.library, draft).ask("Is retry allowed under export errors?", mode="model")
        self.assertEqual("rejected", reply["status"])
        self.assertEqual([], reply["claims"])

    def test_adapter_builds_claims_from_known_options_only(self):
        lookup = {"P1": ("source-1", "故障重试时使用同一任务编号。")}
        self.assertEqual("故障重试时使用同一任务编号。",
                         LocalModel.expand({"selected": ["P1"]}, lookup)["claims"][0]["text"])
        for invalid in ("P2", [], {"key": "P1"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                LocalModel.expand({"selected": [invalid]}, lookup)

    def test_text_pdf_cites_correct_page(self):
        try:
            from pypdf import PdfWriter
            from pypdf.generic import DictionaryObject, DecodedStreamObject, NameObject
        except ImportError:
            self.skipTest("pypdf adapter not installed")
        from io import BytesIO
        writer = PdfWriter()
        for phrase in ("Install checklist and version.", "Retry uses the same snapshot identifier."):
            page = writer.add_blank_page(width=595, height=842)
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): DictionaryObject({
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                })})
            })
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 50 700 Td ({phrase}) Tj ET".encode())
            page[NameObject("/Contents")] = writer._add_object(stream)
        output = BytesIO()
        writer.write(output)
        self.library.ingest("pdf", "Snapshot manual", "v1", "manual.pdf", output.getvalue())
        response = Research(self.library).ask("Which snapshot identifier does retry use?")
        self.assertEqual("answered", response["status"])
        ref = response["claims"][0]["citations"][0]
        self.assertEqual("第 2 页", ref["location"])
        self.assertIn("same snapshot identifier", ref["quote"])


if __name__ == "__main__":
    unittest.main()
