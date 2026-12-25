"""Small local web API. The application never accepts an arbitrary server-side file path."""

import base64
from binascii import Error as Base64Error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from urllib.parse import unquote, urlsplit

from .answers import Research
from .demo import (PUBLIC_ARTICLE_DEMO, REGRESSION_CORPUS, ROOT, format_pages,
                   read_manifest)
from .generation import DeepSeek, api_key
from .text import MAX_BYTES, ResearchError


MAX_BODY = (MAX_BYTES * 4 // 3) + 8192
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


def make_handler(library, local_model=None, *, article_demo=False):
    key = api_key()
    research = Research(library, local_model, DeepSeek(key) if key else None)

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
                port = self.server.server_address[1]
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
                created = is_post and (
                    path == "/api/conversations" or (
                        path == "/api/documents" and not payload["reused"]))
                self.json_reply(payload, 201 if is_post and created else 200)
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
            if path == "/api/conversations":
                return research.conversations.list()
            if path == "/api/demo":
                if not article_demo:
                    raise ResearchError("公开试读清单仅在演示模式提供。", 404)
                return self.demo_info()
            if path == "/api/examples":
                if not article_demo:
                    return []
                return self.demo_info()["examples"]
            if path.startswith("/api/passages/"):
                return library.passage(unquote(path[len("/api/passages/"):]))
            if path.startswith("/api/conversations/"):
                return research.conversations.get(unquote(path[len("/api/conversations/"):]))
            raise ResearchError("未找到该资源。", 404)

        def post(self, path):
            if article_demo and path in {"/api/demo/seed", "/api/documents"}:
                raise ResearchError("试读使用临时库。请在个人文档库中导入文章。", 409)
            if path == "/api/demo/seed":
                library.seed(REGRESSION_CORPUS)
                return self.overview()
            if path == "/api/ask":
                data = self.body(64 * 1024)
                return research.ask(data.get("question"), mode=data.get("mode"),
                                    version_ids=data.get("versionIds"),
                                    conversation_id=data.get("conversationId"))
            if path == "/api/conversations":
                return research.conversations.create(self.body(4096).get("versionId"))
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
            return {**library.overview(), "modelConfigured": local_model is not None, "articleDemo": article_demo,
                    "cloudConfigured": research.generator is not None}

        def demo_info(self):
            manifest = read_manifest(PUBLIC_ARTICLE_DEMO)
            indexed = {}
            for document in library.documents():
                for version in document["versions"]:
                    indexed[(document["key"], version["version"])] = (document, version)
            articles = {}
            by_ref = {}
            for item in manifest.get("documents", []):
                ref = (item.get("key"), item.get("version"))
                found = indexed.get(ref)
                if not found or found[1]["sha256"] != str(item.get("sha256") or "").lower():
                    raise ResearchError("公开试读库未载入清单指定的版本。", 503)
                document, version = found
                pages = item.get("selectedPages")
                page_count = item.get("pageCount")
                if (not isinstance(pages, list) or not pages
                        or any(type(page) is not int for page in pages)
                        or pages != sorted(set(pages))
                        or type(page_count) is not int or not 1 <= pages[0] <= pages[-1] <= page_count):
                    raise ResearchError("公开试读清单的选读页码无效。", 503)
                entry = {
                    "documentKey": document["key"], "versionId": version["id"],
                    "title": item["title"], "version": item["version"],
                    "authors": item.get("authors", []),
                    "sourceUrl": item["sourceUrl"], "pdfUrl": item.get("pdfUrl"),
                    "firstSubmitted": item["firstSubmitted"], "versionDate": item["versionDate"],
                    "license": item["license"], "licenseUrl": item["licenseUrl"],
                    "sha256": item["sha256"], "selectedPages": pages,
                    "pageCount": page_count,
                    "selectedPagesLabel": format_pages(pages),
                    "passageCount": version["passages"], "active": version["active"],
                }
                article = articles.setdefault(document["key"], {
                    "key": document["key"], "title": item["title"],
                    "authors": item.get("authors", []), "versions": [],
                })
                article["title"] = item["title"]
                article["versions"].append(entry)
                by_ref[ref] = entry
            examples = []
            for example in manifest.get("examples", []):
                ref = (example.get("documentKey"), example.get("version"))
                target = by_ref.get(ref)
                if target is None or not isinstance(example.get("question"), str):
                    raise ResearchError("公开试读清单的示例未指向已载入版本。", 503)
                examples.append({
                    "question": example["question"], "documentKey": target["documentKey"],
                    "documentTitle": target["title"], "version": target["version"],
                    "versionId": target["versionId"], "selectedPages": target["selectedPages"],
                    "selectedPagesLabel": target["selectedPagesLabel"],
                })
            return {
                "name": manifest.get("name", ""), "description": manifest.get("description", ""),
                "verifiedAt": manifest.get("verifiedAt", ""),
                "provenance": manifest.get("provenance", ""),
                "articles": list(articles.values()), "examples": examples,
            }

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

    return Handler


def serve(library, port, local_model=None, *, article_demo=False):
    handler = make_handler(library, local_model, article_demo=article_demo)
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"研究工作台 http://127.0.0.1:{port}/", flush=True)
        server.serve_forever()
