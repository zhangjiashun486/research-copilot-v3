from contextlib import closing, redirect_stderr
import hashlib
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

try:
    import pymupdf
except ImportError:  # The production reader only needs pypdf; this is a test fixture builder.
    pymupdf = None

from research_v3.demo import PUBLIC_ARTICLE_DEMO, format_pages, read_manifest
from research_v3.documents import Library
from research_v3.server import make_handler
from research_v3.text import ResearchError, extract


PAGE_MARKERS = ["PAGEONE", "PAGETWO", "PAGETHREE", "PAGEFOUR", "PAGEFIVE"]


@unittest.skipUnless(pymupdf, "PyMuPDF is only used to generate small PDF fixtures")
class SelectedPagesTest(unittest.TestCase):
    @staticmethod
    def make_pdf():
        document = pymupdf.open()
        for number, marker in enumerate(PAGE_MARKERS, 1):
            page = document.new_page(width=595, height=842)
            page.insert_text(
                (54, 72),
                f"{marker} original page {number}. Meaningful text for a citation.",
                fontsize=11,
            )
        return document.tobytes(deflate=True)

    def test_extract_only_selected_pdf_pages_and_preserve_original_numbers(self):
        data = self.make_pdf()
        passages = extract("pdf", data, selected_pages=[2, 4])
        joined = "\n".join(passage.text for passage in passages)
        self.assertEqual(["第 2 页", "第 4 页"], [p.location for p in passages])
        self.assertIn("PAGETWO", joined)
        self.assertIn("PAGEFOUR", joined)
        self.assertNotIn("PAGEONE", joined)
        self.assertNotIn("PAGETHREE", joined)
        self.assertNotIn("PAGEFIVE", joined)

        # Omitting the option keeps the old all-pages behaviour.
        everything = extract("pdf", data)
        self.assertEqual(["第 1 页", "第 2 页", "第 3 页", "第 4 页", "第 5 页"],
                         [p.location for p in everything])

    def test_invalid_page_selections_are_rejected_with_422(self):
        data = self.make_pdf()
        for pages in ([], [0], [-1], [3, 2], [2, 2], [True], [2.0], ["2"], [2, 99]):
            with self.subTest(pages=pages):
                with self.assertRaises(ResearchError) as caught:
                    extract("pdf", data, selected_pages=pages)
                self.assertEqual(422, caught.exception.status)
        with self.assertRaises(ResearchError) as caught:
            extract("md", "# 标题\n\n正文".encode(), selected_pages=[1])
        self.assertEqual(422, caught.exception.status)
        self.assertIn("仅适用于 PDF", str(caught.exception))

    def test_ingested_version_contains_only_selected_pages_with_original_locations(self):
        with TemporaryDirectory() as tmp:
            library = Library(Path(tmp) / "selected.sqlite3")
            version = library.ingest(
                "selected-pdf", "选页样例", "v1", "sample.pdf", self.make_pdf(),
                selected_pages=[2, 4],
            )
            self.assertEqual(2, version["passages"])
            cited = [library.passage(f"{version['id']}-{index}") for index in (1, 2)]
            self.assertEqual(["第 2 页", "第 4 页"], [item["location"] for item in cited])
            self.assertIn("PAGETWO", cited[0]["text"])
            self.assertIn("PAGEFOUR", cited[1]["text"])
            self.assertNotIn("PAGEONE", "\n".join(item["text"] for item in cited))

    def test_same_version_reuses_only_the_same_and_valid_page_selection(self):
        data = self.make_pdf()

        def ingest(library, key, filename, pages=None):
            return library.ingest(
                key, "选页一致性", "v1", filename, data, selected_pages=pages,
            )

        with TemporaryDirectory() as tmp:
            library = Library(Path(tmp) / "scope.sqlite3")
            first = ingest(library, "partial-pdf", "sample.pdf", [1, 3])
            again = ingest(library, "partial-pdf", "renamed.pdf", [1, 3])
            self.assertTrue(again["reused"])
            self.assertEqual(first["id"], again["id"])
            cited = [library.passage(f"{first['id']}-{index}") for index in (1, 2)]
            self.assertEqual(["第 1 页", "第 3 页"], [item["location"] for item in cited])

            for pages in ([2, 4], None):
                with self.subTest(pages=pages):
                    with self.assertRaises(ResearchError) as caught:
                        ingest(library, "partial-pdf", "sample.pdf", pages)
                    self.assertEqual(409, caught.exception.status)
                    self.assertIn("选读页范围", str(caught.exception))
            # Invalid selections fail validation even when the revision already exists.
            for pages in ([], [3, 2], [2, 2], [6]):
                with self.subTest(invalid=pages):
                    with self.assertRaises(ResearchError) as caught:
                        ingest(library, "partial-pdf", "sample.pdf", pages)
                    self.assertEqual(422, caught.exception.status)
            self.assertEqual(1, len(library.documents()[0]["versions"]))

            # Omitting a selection and explicitly selecting every page are the same scope.
            for key in ("all-first", "explicit-full-first"):
                library = Library(Path(tmp) / f"{key}.sqlite3")
                selected = None if key == "all-first" else list(range(1, len(PAGE_MARKERS) + 1))
                first = ingest(library, key, "original.pdf", selected)
                full = None if key == "explicit-full-first" else list(range(1, len(PAGE_MARKERS) + 1))
                again = ingest(library, key, "renamed.pdf", full)
                self.assertTrue(again["reused"])
                self.assertEqual(first["id"], again["id"])
                with self.assertRaises(ResearchError) as caught:
                    ingest(library, key, "original.pdf", [1, 2, 3, 4])
                self.assertEqual(409, caught.exception.status)

    def test_legacy_index_rereads_text_reuse_but_refuses_unknown_pdf_scope(self):
        data = self.make_pdf()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.sqlite3"
            before = Library(path)
            notes = before.ingest("notes", "笔记", "v1", "notes.md", "# 笔记\n\n可复用的原文。".encode())
            pdf = before.ingest(
                "legacy-pdf", "旧版 PDF", "v1", "sample.pdf", data, selected_pages=[1, 2],
            )
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("ALTER TABLE versions DROP COLUMN selected_pages")
                connection.commit()

            migrated = Library(path)
            with migrated.connect() as connection:
                stored = {row["revision"] + row["format"]: row["selected_pages"]
                          for row in connection.execute("SELECT revision,format,selected_pages FROM versions")}
            self.assertEqual({"v1md": "all", "v1pdf": "unknown"}, stored)

            reused = migrated.ingest("notes", "笔记", "v1", "notes.md", "# 笔记\n\n可复用的原文。".encode())
            self.assertTrue(reused["reused"])
            self.assertEqual(notes["id"], reused["id"])
            with self.assertRaises(ResearchError) as caught:
                migrated.ingest(
                    "legacy-pdf", "旧版 PDF", "v1", "sample.pdf", data, selected_pages=[1, 2],
                )
            self.assertEqual(409, caught.exception.status)
            self.assertIn("旧索引", str(caught.exception))
            replacement = migrated.ingest(
                "legacy-pdf", "新版 PDF", "v2", "sample.pdf", data, selected_pages=[4],
            )
            self.assertFalse(replacement["reused"])
            self.assertNotEqual(pdf["id"], replacement["id"])
            self.assertEqual(1, replacement["passages"])

    def test_seed_requires_matching_sha256_and_rolls_back_bad_manifest(self):
        data = self.make_pdf()
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo"
            root.mkdir()
            (root / "sample.pdf").write_bytes(data)
            item = {
                "key": "sample", "title": "选页样例", "version": "v1",
                "file": "sample.pdf", "sha256": hashlib.sha256(data).hexdigest(),
                "selectedPages": [2, 4],
            }
            (root / "manifest.json").write_text(
                json.dumps({"documents": [item]}, ensure_ascii=False), encoding="utf-8")
            library = Library(Path(tmp) / "seed.sqlite3")
            overview = library.seed(root)
            self.assertEqual({"documents": 1, "versions": 1, "passages": 2}, overview)
            with library.connect() as connection:
                locations = [row["location"] for row in connection.execute(
                    "SELECT location FROM passages ORDER BY rowid")]
            self.assertEqual(["第 2 页", "第 4 页"], locations)

            bad = {**item, "key": "tampered", "version": "v1", "sha256": "0" * 64}
            (root / "manifest.json").write_text(
                json.dumps({"documents": [item, bad]}, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ResearchError) as caught:
                library.seed(root)
            self.assertEqual(409, caught.exception.status)
            self.assertIn("SHA-256", str(caught.exception))
            self.assertEqual(overview, library.overview())

    def test_page_label_formats_runs_singletons_and_full_range(self):
        self.assertEqual("第 1–9、13、16 页", format_pages([1, 2, 3, 4, 5, 6, 7, 8, 9, 13, 16]))
        self.assertEqual("第 13 页", format_pages([13]))
        self.assertEqual("第 1–37 页", format_pages(list(range(1, 38))))


class FakeDeepSeek:
    instances = []

    def __init__(self, key):
        self.key = key
        self.calls = []
        FakeDeepSeek.instances.append(self)

    def __call__(self, mode, question, sources, history=()):
        self.calls.append(mode)
        return {"decision": "abstain", "reason": "insufficient_evidence"}

    def map_chunk(self, mode, question, chunk, history=()):
        self.calls.append(f"map:{mode}")
        return {"decision": "none"}

    def reduce_notes(self, mode, question, notes, history=()):
        self.calls.append(f"reduce:{mode}")
        return {"decision": "abstain", "reason": "insufficient_evidence"}


class PublicDemoServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.library = Library(Path(cls.tmp.name) / "public.sqlite3")
        cls.stats = cls.library.seed(PUBLIC_ARTICLE_DEMO)
        FakeDeepSeek.instances = []
        with patch("research_v3.server.api_key", return_value="sk-unit"), patch(
                "research_v3.server.DeepSeek", FakeDeepSeek):
            cls.server = ThreadingHTTPServer(
                ("127.0.0.1", 0), make_handler(cls.library, article_demo=True))
        cls.generator = FakeDeepSeek.instances[-1]
        cls.port = cls.server.server_address[1]
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.addClassCleanup(cls.thread.join, 2)
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

    def request(self, method, path, payload=None):
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {} if body is None else {"Content-Type": "application/json"}
        with redirect_stderr(StringIO()):
            connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
            try:
                connection.request(method, path, body=body, headers=headers)
                response = connection.getresponse()
                return response.status, json.loads(response.read())
            finally:
                connection.close()

    def test_overview_and_demo_metadata_are_real_public_sources(self):
        status, overview = self.request("GET", "/api/overview")
        self.assertEqual(200, status)
        self.assertEqual({"documents": 4, "versions": 8, "passages": 787}, {
            key: overview[key] for key in ("documents", "versions", "passages")})
        self.assertTrue(overview["articleDemo"])
        self.assertTrue(overview["cloudConfigured"], "the fake provider is configured throughout this test")
        self.assertEqual(self.stats, {key: overview[key] for key in self.stats})

        status, info = self.request("GET", "/api/demo")
        self.assertEqual(200, status)
        self.assertIn("2026-12-21", info["verifiedAt"])
        self.assertIn("arXiv", info["provenance"])
        self.assertIn("CC BY 4.0", info["provenance"])
        self.assertEqual(4, len(info["articles"]))
        self.assertEqual(8, sum(len(article["versions"]) for article in info["articles"]))
        manifest = read_manifest(PUBLIC_ARTICLE_DEMO)
        expected = {(item["key"], item["version"]): item for item in manifest["documents"]}

        returned = set()
        for article in info["articles"]:
            self.assertTrue(article["title"])
            self.assertTrue(article["authors"])
            for version in article["versions"]:
                ref = (article["key"], version["version"])
                returned.add(ref)
                source = expected[ref]
                self.assertEqual(source["sha256"], version["sha256"])
                self.assertEqual(source["selectedPages"], version["selectedPages"])
                self.assertEqual(format_pages(source["selectedPages"]), version["selectedPagesLabel"])
                self.assertEqual("CC BY 4.0", version["license"])
                self.assertEqual("https://creativecommons.org/licenses/by/4.0/", version["licenseUrl"])
                self.assertEqual(source["pdfUrl"], version["pdfUrl"])
                self.assertTrue(version["sourceUrl"].startswith("https://arxiv.org/abs/"))
                self.assertEqual(source["firstSubmitted"], version["firstSubmitted"])
                self.assertEqual(source["versionDate"], version["versionDate"])
                self.assertEqual(len(version["sha256"]), 64)
                with self.library.connect() as connection:
                    count = connection.execute(
                        "SELECT count(*) FROM passages WHERE version_id=?",
                        (version["versionId"],)).fetchone()[0]
                    rows = connection.execute(
                        "SELECT location FROM passages WHERE version_id=?",
                        (version["versionId"],)).fetchall()
                self.assertEqual(count, version["passageCount"])
                found_pages = sorted({int(re.search(r"第 (\d+) 页", row["location"]).group(1))
                                      for row in rows})
                self.assertEqual(version["selectedPages"], found_pages)
        self.assertEqual(set(expected), returned)
        self.assertEqual(146, sum(len(version["selectedPages"])
                                  for article in info["articles"]
                                  for version in article["versions"]))
        # At least one article is a genuinely multi-page, long-form reading sample.
        self.assertTrue(any(len(version["selectedPages"]) >= 10
                            for article in info["articles"]
                            for version in article["versions"]))

    def test_examples_are_pinned_to_actual_versions_and_answered_without_cloud_calls(self):
        status, examples = self.request("GET", "/api/examples")
        self.assertEqual(200, status)
        self.assertEqual(8, len(examples))
        status, info = self.request("GET", "/api/demo")
        versions = {v["versionId"]: v for article in info["articles"] for v in article["versions"]}
        self.assertEqual(set(versions), {example["versionId"] for example in examples})
        calls_before = len(self.generator.calls)
        for example in examples:
            self.assertEqual(versions[example["versionId"]]["selectedPages"],
                             example["selectedPages"])
            with self.subTest(version=example["version"]):
                status, reply = self.request("POST", "/api/ask", {
                    "question": example["question"],
                    "versionIds": [example["versionId"]],
                })
                self.assertEqual(200, status)
                self.assertEqual("answered", reply["status"], reply.get("reason"))
                self.assertEqual("extract", reply["mode"])
                self.assertFalse(reply["modelInvoked"])
                self.assertTrue(reply["claims"])
                citations = reply["claims"][0]["citations"]
                self.assertTrue(citations)
                for citation in citations:
                    cited = self.library.passage(citation["id"])
                    self.assertIn(cited["location"],
                                  [f"第 {page} 页" for page in example["selectedPages"]])
                    self.assertEqual(example["version"], cited["version"])
        self.assertEqual(calls_before, len(self.generator.calls),
                         "default/no-mode reads must never invoke the configured cloud provider")

    def test_explicit_cloud_mode_is_opt_in(self):
        _, examples = self.request("GET", "/api/examples")
        calls_before = len(self.generator.calls)
        status, reply = self.request("POST", "/api/ask", {
            "question": examples[0]["question"], "mode": "explain",
            "versionIds": [examples[0]["versionId"]],
        })
        self.assertEqual(200, status)
        self.assertTrue(reply["modelInvoked"])
        self.assertEqual("abstain", reply["decision"])
        explicit_calls = self.generator.calls[calls_before:]
        self.assertTrue(explicit_calls)
        self.assertTrue(set(explicit_calls) <= {"explain", "map:explain", "reduce:explain"})

    def test_demo_is_read_only_and_cannot_be_replaced_by_synthetic_cache_demo(self):
        status, before = self.request("GET", "/api/overview")
        self.assertEqual(200, status)
        status, published = self.request("POST", "/api/documents", {
            "key": "private-note", "title": "私人笔记", "version": "v1",
            "filename": "note.md", "dataBase64": "I+enkeS5iuaWh+S7tg==",
        })
        self.assertEqual(409, status)
        self.assertIn("临时库", published["detail"])
        status, replaced = self.request("POST", "/api/demo/seed", {})
        self.assertEqual(409, status)
        self.assertIn("临时库", replaced["detail"])
        status, after = self.request("GET", "/api/overview")
        self.assertEqual(200, status)
        self.assertEqual(before, after)

    def test_standalone_server_does_not_expose_public_demo_manifest(self):
        with TemporaryDirectory() as tmp, patch("research_v3.server.api_key", return_value=None):
            library = Library(Path(tmp) / "personal.sqlite3")
            server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(library))
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(thread.join, 2)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            port = server.server_address[1]
            with redirect_stderr(StringIO()):
                connection = HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    connection.request("GET", "/api/demo")
                    response = connection.getresponse()
                    detail = json.loads(response.read())
                finally:
                    connection.close()
            self.assertEqual(404, response.status)
            self.assertIn("仅在演示模式", detail["detail"])


if __name__ == "__main__":
    unittest.main()
