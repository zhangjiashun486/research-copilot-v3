"""Small local web API. The application never accepts an arbitrary server-side file path."""

import base64
from binascii import Error as Base64Error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .answers import Research
from .evaluate import load_questions
from .text import MAX_BYTES, ResearchError


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo_corpus"
QUESTIONS = ROOT / "benchmarks" / "questions.json"
MAX_BODY = (MAX_BYTES * 4 // 3) + 8192
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


def serve(library, port, local_model=None):
    research = Research(library, local_model)

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(85)

        def do_GET(self):
            self.dispatch(False)

        def do_POST(self):
            self.dispatch(True)

        def dispatch(self, is_post):
            try:
                if self.headers.get("Host", "").lower() not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
                    raise ResearchError("此服务仅支持本机地址。", 403)
                origin = self.headers.get("Origin")
                if origin and origin not in {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}:
                    raise ResearchError("请从本机工作台操作。", 403)
                path = urlsplit(self.path).path
                if not is_post and path in STATIC:
                    name, mime = STATIC[path]
                    self.reply((ROOT / "static" / name).read_bytes(), 200, mime)
                    return
                if not is_post and path == "/favicon.ico":
                    self.reply(b"", 204, "image/x-icon")
                    return
                if is_post:
                    payload = self.post(path)
                else:
                    payload = self.get(path)
                self.json_reply(payload, 201 if is_post and path == "/api/documents" and not payload["reused"] else 200)
            except ResearchError as error:
                self.json_reply({"detail": str(error)}, error.status)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:
                logging.exception("Local request failed")
                self.json_reply({"detail": "本地服务处理失败，请检查运行日志。"}, 500)

        def get(self, path):
            if path == "/api/overview":
                return self.overview()
            if path == "/api/documents":
                return library.documents()
            if path == "/api/examples":
                return [{"question": item["question"]} for item in load_questions(QUESTIONS)
                        if item["expected"] == "answer" and not item.get("only")][:5]
            if path.startswith("/api/passages/"):
                return library.passage(unquote(path[len("/api/passages/"):]))
            raise ResearchError("未找到该资源。", 404)

        def post(self, path):
            if path == "/api/demo/seed":
                library.seed(DEMO)
                return self.overview()
            if path == "/api/ask":
                data = self.body(64 * 1024)
                return research.ask(data.get("question"), mode=data.get("mode", "extract"),
                                    version_ids=data.get("versionIds"))
            if path == "/api/documents":
                data = self.body(MAX_BODY)
                encoded = data.get("dataBase64")
                if not isinstance(encoded, str):
                    raise ResearchError("缺少文件内容。")
                try:
                    decoded = base64.b64decode(encoded, validate=True)
                except (ValueError, Base64Error) as error:
                    raise ResearchError("文件内容编码错误。") from error
                return library.ingest(data.get("key"), data.get("title"), data.get("version"),
                                      data.get("filename"), decoded)
            raise ResearchError("未找到该操作。", 404)

        def body(self, maximum):
            if self.headers.get_content_type() != "application/json":
                raise ResearchError("请求需要 JSON 内容。", 415)
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError as error:
                raise ResearchError("无效的请求长度。", 411) from error
            if not 1 <= length <= maximum:
                raise ResearchError("请求太大或为空。", 413)
            try:
                value = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, UnicodeError) as error:
                raise ResearchError("请求正文不是有效 JSON。") from error
            if not isinstance(value, dict):
                raise ResearchError("JSON 正文必须是对象。")
            return value

        def overview(self):
            return {**library.overview(), "modelConfigured": local_model is not None}

        def json_reply(self, value, code):
            self.reply(json.dumps(value, ensure_ascii=False).encode("utf-8"), code,
                       "application/json; charset=utf-8")

        def reply(self, value, code, mime):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(value)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.end_headers()
            if value:
                self.wfile.write(value)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"研究工作台 http://127.0.0.1:{port}/", flush=True)
        server.serve_forever()
