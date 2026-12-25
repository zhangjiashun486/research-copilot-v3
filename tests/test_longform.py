from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from research_v3.answers import Research
from research_v3.documents import Library
from research_v3.longform import chunk_passages, generate_long
from research_v3.text import ResearchError


def source(index, text="原文段落。", heading="标题"):
    return {"id": f"id-{index}", "document": "长文", "docKey": "long", "version": "v1",
            "location": f"第 {index} 行", "heading": heading, "text": text}


class FakeLongGenerator:
    def __init__(self, note_text="一条原文笔记。", final_refs=("N1",), bad_map=False,
                 bad_reduce=False, empty_first=False):
        self.note_text = note_text
        self.final_refs = list(final_refs)
        self.bad_map = bad_map
        self.bad_reduce = bad_reduce
        self.empty_first = empty_first
        self.map_calls = []
        self.reduce_calls = []

    def map_chunk(self, mode, question, sources, history=()):
        self.map_calls.append((mode, question, list(sources), list(history)))
        if self.bad_map:
            return {"decision": "notes", "notes": [{"text": "伪造", "refs": ["P99"]}]}
        if self.empty_first and not self.map_calls[:-1]:
            return {"decision": "none"}
        return {"decision": "notes", "notes": [{"text": self.note_text, "refs": ["P1"]}]}

    def reduce_notes(self, mode, question, notes, history=()):
        self.reduce_calls.append((mode, question, list(notes), list(history)))
        if self.bad_reduce:
            return {"decision": "answer",
                    "claims": [{"text": "引用不存在", "refs": ["N99"]}]}
        return {"decision": "answer",
                "claims": [{"text": "综合后的最终回答。", "refs": self.final_refs}]}


class LongformTest(unittest.TestCase):
    def test_chunking_respects_character_and_passage_limits(self):
        sources = [source(i, "字" * 9, "标") for i in range(5)]
        chunks = chunk_passages(sources, max_chars=20, max_passages=2, max_chunks=10)
        self.assertEqual([[0, 1], [2, 3], [4]], [[sources.index(row) for row in chunk] for chunk in chunks])
        with self.assertRaises(ResearchError) as caught:
            chunk_passages(sources, max_chars=20, max_passages=2, max_chunks=2)
        self.assertEqual(413, caught.exception.status)

    def test_map_reduce_expands_note_refs_to_original_citations(self):
        generator = FakeLongGenerator()
        history = [{"status": "answered", "question": "之前的问题", "claims": [{"text": "旧回答"}]}]
        sources = [source(i, f"第 {i} 段原文。") for i in range(3)]
        result, metadata = generate_long(generator, "summary", "总结全文", sources, history=history)
        claims = result["claims"]
        self.assertEqual("一条原文笔记。", generator.reduce_calls[0][2][0]["text"])
        self.assertEqual(1, len(claims[0]["citations"]))
        self.assertEqual(["id-0"], [ref["id"] for ref in claims[0]["citations"]])
        self.assertEqual("第 0 段原文。", claims[0]["citations"][0]["quote"])
        self.assertEqual(history, generator.map_calls[0][3])
        self.assertEqual(history, generator.reduce_calls[0][3])
        self.assertEqual({"strategy": "chunked_map_reduce", "sourcePassages": 3, "chunks": 1,
                          "mapCalls": 1, "emptyChunks": 0, "noteCount": 1, "reduceCalls": 1}, metadata)

    def test_empty_notes_skip_reduce_and_bad_notes_fail_closed(self):
        empty = FakeLongGenerator(empty_first=True)
        result, metadata = generate_long(empty, "summary", "总结", [source(0)])
        self.assertEqual(("abstain", "insufficient_evidence", "no_extracted_notes", []),
                         (result["decision"], result["reason"], result["abstainSource"], result["claims"]))
        self.assertEqual(1, metadata["emptyChunks"])
        self.assertEqual(0, metadata["noteCount"])
        self.assertEqual(0, metadata["reduceCalls"])
        self.assertEqual([], empty.reduce_calls)

        bad_map = FakeLongGenerator(bad_map=True)
        with self.assertRaisesRegex(ValueError, "第 1/1 个分块"):
            generate_long(bad_map, "summary", "总结", [source(0)])
        self.assertEqual([], bad_map.reduce_calls)

        bad_reduce = FakeLongGenerator(bad_reduce=True)
        with self.assertRaisesRegex(ValueError, "最终核验"):
            generate_long(bad_reduce, "summary", "总结", [source(0)])

    def test_notes_draft_without_explicit_decision_is_a_protocol_error(self):
        generator = FakeLongGenerator()
        generator.map_chunk = lambda *args, **kwargs: {"claims": []}
        with self.assertRaises(ValueError) as caught:
            generate_long(generator, "summary", "总结", [source(0)])
        self.assertEqual("protocol", caught.exception.kind)
        self.assertIn("decision", str(caught.exception))

    def test_generator_without_map_reduce_is_rejected(self):
        with self.assertRaises(ResearchError) as caught:
            generate_long(lambda *args: {}, "summary", "总结", [source(0)])
        self.assertEqual(422, caught.exception.status)


class LongResearchTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.library = Library(Path(tmp.name) / "long.sqlite3")

    def test_research_uses_map_reduce_over_three_hundred_passages(self):
        body = "# 长文\n\n" + "\n\n".join(f"第{i}段记录实验观察。" for i in range(305))
        version = self.library.ingest("long", "长文", "v1", "long.md", body.encode())
        generator = FakeLongGenerator()
        result = Research(self.library, generator=generator).ask("这篇长文讲了什么？", mode="summary")
        self.assertEqual("answered", result["status"])
        self.assertEqual("chunked_map_reduce", result["generation"]["strategy"])
        self.assertEqual(305, result["generation"]["sourcePassages"])
        self.assertEqual(3, len(generator.map_calls))
        self.assertEqual([120, 120, 65], [len(call[2]) for call in generator.map_calls[:3]])
        self.assertEqual(1, len(generator.reduce_calls))
        self.assertEqual(3, result["generation"]["noteCount"])
        citation = result["claims"][0]["citations"][0]
        self.assertEqual(version["version"], citation["version"])
        self.assertEqual("长文", citation["document"])
        self.assertEqual("第0段记录实验观察。", citation["quote"])

    def test_research_keeps_single_pass_for_short_articles(self):
        self.library.ingest("short", "短文", "v1", "short.md", "# 短文\n\n一段话。".encode())
        def generate(mode, question, sources):
            return {"decision": "answer", "claims": [{"text": "一段话。", "refs": ["P1"]}]}
        result = Research(self.library, generator=generate).ask("总结", mode="summary")
        self.assertEqual("single_pass", result["generation"]["strategy"])
        self.assertEqual(1, result["generation"]["modelCalls"])

    def test_article_over_hard_limit_is_rejected_with_413(self):
        body = "\n\n".join(f"段{i}。" for i in range(1501))
        self.library.ingest("huge", "超长文", "v1", "huge.md", body.encode())
        with self.assertRaises(ResearchError) as caught:
            Research(self.library, generator=FakeLongGenerator()).ask("总结", mode="summary")
        self.assertEqual(413, caught.exception.status)


if __name__ == "__main__":
    unittest.main()
