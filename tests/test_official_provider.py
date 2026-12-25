from contextlib import redirect_stderr, redirect_stdout
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
import os
from tempfile import TemporaryDirectory
from threading import Thread
from types import ModuleType
import sys
import unittest
from unittest.mock import patch

from research_v3 import __main__ as cli_module
from research_v3 import generation
from research_v3.answers import Research
from research_v3.demo import ARTICLE_DEMO
from research_v3.documents import Library
from research_v3.generation import DeepSeek


class FakeResponse:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit):
        self.limit = limit
        return json.dumps(self.value, ensure_ascii=False).encode("utf-8")


class FakeOpener:
    def __init__(self, response):
        self.response = response
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        return FakeResponse(self.response)


class CredentialTest(unittest.TestCase):
    def test_environment_key_is_trimmed_and_takes_priority(self):
        with patch.dict(os.environ, {generation.KEY_ENV: "  sk-env-test  "}, clear=True):
            self.assertEqual("sk-env-test", generation.api_key())

    def test_missing_file_is_offline(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"LOCALAPPDATA": tmp}, clear=True):
            self.assertIsNone(generation.api_key())

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI storage")
    def test_windows_dpapi_file_is_read_only_from_the_new_location(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / generation.KEY_DIR
            directory.mkdir()
            path = directory / generation.KEY_FILE
            path.write_bytes(b"sealed-test-blob")
            fake = ModuleType("win32crypt")
            calls = []

            def unprotect(data, *args):
                calls.append((data, args))
                return None, "  sk-stored-test\n".encode("utf-8")

            fake.CryptUnprotectData = unprotect
            with patch.dict(os.environ, {"LOCALAPPDATA": tmp}, clear=True), patch.dict(
                    sys.modules, {"win32crypt": fake}):
                self.assertEqual("sk-stored-test", generation.api_key())
            self.assertEqual([(b"sealed-test-blob", (None, None, None, 1))], calls)

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI storage")
    def test_bad_or_empty_dpapi_blob_is_ignored(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / generation.KEY_DIR
            directory.mkdir()
            (directory / generation.KEY_FILE).write_bytes(b"bad")
            fake = ModuleType("win32crypt")
            fake.CryptUnprotectData = lambda *args: (_ for _ in ()).throw(OSError("bad blob"))
            with patch.dict(os.environ, {"LOCALAPPDATA": tmp}, clear=True), patch.dict(
                    sys.modules, {"win32crypt": fake}):
                self.assertIsNone(generation.api_key())
            fake.CryptUnprotectData = lambda *args: (None, b"  \n")
            with patch.dict(os.environ, {"LOCALAPPDATA": tmp}, clear=True), patch.dict(
                    sys.modules, {"win32crypt": fake}):
                self.assertIsNone(generation.api_key())


class OfficialRequestTest(unittest.TestCase):
    def test_official_endpoint_and_request_shape(self):
        opened = FakeOpener({
            "choices": [{"finish_reason": "stop", "message": {"content": '{"claims":[]}'}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
        })
        with patch.object(generation, "build_opener", return_value=opened) as builder:
            generator = DeepSeek("sk-test")
        self.assertEqual(1, builder.call_count)
        response = generator._complete("system text", {"question": "测试"}, 2400)
        self.assertEqual({"claims": []}, response)
        self.assertEqual({"calls": 1, "prompt_tokens": 10, "completion_tokens": 2,
                          "total_tokens": 12}, generator.usage)
        self.assertEqual(1, len(opened.requests))
        request, timeout = opened.requests[0]
        self.assertEqual(65, timeout)
        self.assertEqual("https://api.deepseek.com/chat/completions", request.full_url)
        headers = {key.lower(): value for key, value in request.header_items()}
        self.assertEqual("Bearer sk-test", headers["authorization"])
        self.assertEqual("application/json", headers["content-type"])
        self.assertNotIn("x-opencode-session", headers)
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual("deepseek-flash", body["model"])
        self.assertEqual({"type": "disabled"}, body["thinking"])
        self.assertEqual({"type": "json_object"}, body["response_format"])
        self.assertEqual(2400, body["max_tokens"])
        self.assertEqual([{"role": "system", "content": "system text"},
                          {"role": "user", "content": '{"question": "测试"}'}], body["messages"])


class DefaultRoutingTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "official.db"
        self.library = Library(self.db)
        self.library.seed(ARTICLE_DEMO)

    def test_research_defaults_to_local_extract_and_only_calls_cloud_when_chosen(self):
        calls = []

        def generate(mode, question, sources, history=()):
            calls.append((mode, len(sources)))
            return {"decision": "answer",
                    "claims": [{"text": "缓存实验的样本量是五百次请求。", "refs": ["P1"]}]}

        research = Research(self.library, generator=generate)
        reply = research.ask("缓存实验的样本量是多少次请求？")
        self.assertEqual("extract", reply["mode"])
        self.assertFalse(reply["modelInvoked"])
        self.assertEqual("answered", reply["status"])
        self.assertEqual([], calls)

        offline = research.ask("缓存实验的样本量是多少次请求？", mode="extract")
        self.assertEqual("extract", offline["mode"])
        self.assertFalse(offline["modelInvoked"])
        self.assertEqual([], calls)

        online = research.ask("缓存实验的样本量是多少次请求？", mode="explain")
        self.assertEqual("explain", online["mode"])
        self.assertTrue(online["modelInvoked"])
        self.assertEqual("answered", online["status"])
        self.assertEqual(["explain"], [call[0] for call in calls])
        self.assertGreater(calls[0][1], 0)

        no_cloud = Research(self.library, generator=None)
        fallback = no_cloud.ask("缓存实验的样本量是多少次请求？")
        self.assertEqual("extract", fallback["mode"])
        self.assertFalse(fallback["modelInvoked"])
        self.assertEqual("answered", fallback["status"])

    def test_cloud_history_does_not_make_the_next_turn_implicitly_online(self):
        calls = []

        def generate(mode, question, sources, history=()):
            calls.append(mode)
            return {"decision": "answer",
                    "claims": [{"text": "缓存实验的样本量是五百次请求。", "refs": ["P1"]}]}

        research = Research(self.library, generator=generate)
        conversation = research.conversations.create()
        chosen = research.ask("缓存实验的样本量是多少次请求？", mode="summary",
                              conversation_id=conversation["id"])
        self.assertEqual("summary", chosen["mode"])
        self.assertEqual(["summary"], calls)
        default = research.ask("缓存实验的样本量是多少次请求？", conversation_id=conversation["id"])
        self.assertEqual("extract", default["mode"])
        self.assertFalse(default["modelInvoked"])
        self.assertEqual(["summary"], calls)

    def test_http_missing_mode_stays_offline_even_when_official_provider_is_configured(self):
        instances = []

        class FakeDeepSeek:
            def __init__(self, key):
                self.key = key
                self.calls = []
                instances.append(self)

            def __call__(self, mode, question, sources, history=()):
                self.calls.append(mode)
                return {"decision": "abstain", "reason": "insufficient_evidence"}

        from research_v3 import server as server_module

        with patch.object(server_module, "api_key", return_value="sk-unit"), patch.object(
                server_module, "DeepSeek", FakeDeepSeek):
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server_module.make_handler(self.library))
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        port = httpd.server_address[1]

        def request(method, path, payload=None):
            body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers = {} if body is None else {"Content-Type": "application/json"}
            with redirect_stderr(StringIO()):
                connection = HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    connection.request(method, path, body=body, headers=headers)
                    response = connection.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    connection.close()

        status, overview = request("GET", "/api/overview")
        self.assertEqual((200, True), (status, overview["cloudConfigured"]))
        status, reply = request("POST", "/api/ask", {"question": "缓存实验的样本量是多少次请求？"})
        self.assertEqual(200, status)
        self.assertEqual("extract", reply["mode"])
        self.assertFalse(reply["modelInvoked"])
        self.assertEqual("answered", reply["status"])
        self.assertEqual([], instances[0].calls)

        status, reply = request("POST", "/api/ask", {
            "question": "缓存实验的样本量是多少次请求？", "mode": "explain"})
        self.assertEqual(200, status)
        self.assertEqual("explain", reply["mode"])
        self.assertTrue(reply["modelInvoked"])
        self.assertEqual(["explain"], instances[0].calls)
        self.assertEqual("sk-unit", instances[0].key)

        status, reply = request("POST", "/api/ask", {
            "question": "缓存实验的样本量是多少次请求？", "mode": "extract"})
        self.assertEqual(200, status)
        self.assertEqual("extract", reply["mode"])
        self.assertFalse(reply["modelInvoked"])
        self.assertEqual(["explain"], instances[0].calls)

    def test_cli_default_ask_never_uses_a_stored_key_without_explicit_generate(self):
        instances = []

        class FakeDeepSeek:
            def __init__(self, key):
                self.key = key
                self.calls = []
                instances.append(self)

            def __call__(self, mode, question, sources, history=()):
                self.calls.append(mode)
                return {"decision": "abstain", "reason": "insufficient_evidence"}

        def run(*extra):
            argv = ["research_v3", "--db", str(self.db), "ask",
                    "缓存实验的样本量是多少次请求？", *extra]
            stdout = StringIO()
            with patch.object(cli_module, "api_key", return_value="sk-unit"), patch.object(
                    cli_module, "DeepSeek", FakeDeepSeek), patch.object(sys, "argv", argv), \
                    redirect_stdout(stdout):
                code = cli_module.main()
            return code, json.loads(stdout.getvalue())

        code, reply = run()
        self.assertEqual(0, code)
        self.assertEqual("extract", reply["mode"])
        self.assertFalse(reply["modelInvoked"])
        self.assertEqual("answered", reply["status"])
        self.assertEqual([], instances)

        code, reply = run("--generate", "explain")
        self.assertEqual(0, code)
        self.assertEqual("explain", reply["mode"])
        self.assertTrue(reply["modelInvoked"])
        self.assertEqual(["explain"], instances[-1].calls)
        self.assertEqual("sk-unit", instances[-1].key)


if __name__ == "__main__":
    unittest.main()
