from contextlib import redirect_stderr
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import json
import unittest
from unittest.mock import patch

from research_v3.documents import Library
from research_v3.server import make_handler


class ServerTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.library = Library(Path(tmp.name) / "server.sqlite3")
        self.article = self.library.ingest(
            "cache", "缓存实验", "v1", "cache.md",
            "# 缓存实验\n\n缓存实验的样本量是 500 次请求。\n\n后续请求通常命中内存缓存。".encode())
        # Keep the existing HTTP tests independent of any credential installed on this machine.
        with patch("research_v3.server.api_key", return_value=None):
            self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.library))
        self.port = self.server.server_address[1]
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, payload=None):
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {} if body is None else {"Content-Type": "application/json"}
        with redirect_stderr(StringIO()):
            connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
            try:
                connection.request(method, path, body=body, headers=headers)
                response = connection.getresponse()
                return response.status, json.loads(response.read())
            finally:
                connection.close()

    def test_read_only_listings_are_200_and_new_conversation_is_201(self):
        status, documents = self.request("GET", "/api/documents")
        self.assertEqual(200, status)
        self.assertEqual(["cache"], [item["key"] for item in documents])
        self.assertEqual([self.article["id"]], [version["id"] for version in documents[0]["versions"]])

        status, conversations = self.request("GET", "/api/conversations")
        self.assertEqual(200, status)
        self.assertEqual([], conversations)

        status, created = self.request("POST", "/api/conversations", {})
        self.assertEqual(201, status)
        self.assertEqual("新对话", created["title"])
        self.assertIsNone(created["versionId"])

        status, conversations = self.request("GET", "/api/conversations")
        self.assertEqual(200, status)
        self.assertEqual([created["id"]], [item["id"] for item in conversations])
        status, detail = self.request("GET", f"/api/conversations/{created['id']}")
        self.assertEqual(200, status)
        self.assertEqual([], detail["turns"])


if __name__ == "__main__":
    unittest.main()
