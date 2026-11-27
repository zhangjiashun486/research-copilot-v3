"""Transactions for immutable source versions and exact paragraph references."""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from .text import MAX_BYTES, ResearchError, extract, terms


KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,47}\Z")
FORMATS = {"md", "txt", "pdf"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    doc_key TEXT PRIMARY KEY, title TEXT NOT NULL, active_version TEXT
);
CREATE TABLE IF NOT EXISTS versions (
    id TEXT PRIMARY KEY, doc_key TEXT NOT NULL REFERENCES documents(doc_key),
    title TEXT NOT NULL, revision TEXT NOT NULL, filename TEXT NOT NULL, format TEXT NOT NULL,
    sha TEXT NOT NULL, created TEXT NOT NULL,
    UNIQUE (doc_key, revision)
);
CREATE TABLE IF NOT EXISTS passages (
    rowid INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
    version_id TEXT NOT NULL REFERENCES versions(id),
    heading TEXT NOT NULL, location TEXT NOT NULL, body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS passages_version ON passages(version_id,rowid);
CREATE VIRTUAL TABLE IF NOT EXISTS passage_search USING fts5(body_tokens, heading_tokens, title_tokens);
"""
META = """
    SELECT v.id,v.title,v.revision,v.sha,v.format,v.filename,v.created,
           d.active_version,(SELECT count(*) FROM passages WHERE version_id=v.id) AS passage_count
    FROM versions v JOIN documents d ON d.doc_key=v.doc_key
"""
REF_COLUMNS = "p.id,v.doc_key,v.title,v.revision,v.filename,v.sha,p.heading,p.location,p.body"


class Library:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)

    @contextmanager
    def connect(self, *, transaction=None):
        connection = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            if transaction:
                connection.execute(transaction)
            yield connection
            if transaction:
                connection.commit()
        except BaseException:
            if transaction:
                connection.rollback()
            raise
        finally:
            connection.close()

    def ingest(self, key, title, revision, filename, data):
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise ResearchError("文档代号需要 1 至 48 位小写字母、数字或短横线。")
        title = title.strip() if isinstance(title, str) else ""
        revision = revision.strip() if isinstance(revision, str) else ""
        if not 1 <= len(title) <= 120 or not 1 <= len(revision) <= 40:
            raise ResearchError("文档标题须为 1 至 120 个字符，版本须为 1 至 40 个字符。")
        filename = filename.replace("\\", "/").rsplit("/", 1)[-1] if isinstance(filename, str) else ""
        extension = filename.rpartition(".")[2].lower()
        if not filename or len(filename) > 255 or extension not in FORMATS:
            raise ResearchError("请选择 .md、.txt 或 .pdf 文件。")
        if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_BYTES:
            raise ResearchError("文件不能为空且不能超过 8 MiB。", 413)
        sha = hashlib.sha256(data).hexdigest()
        with self.connect() as conn:
            reused = self._reused(conn, key, revision, sha)
            if reused:
                return reused
        passages = extract(extension, data)
        with self.connect(transaction="BEGIN IMMEDIATE") as conn:
            reused = self._reused(conn, key, revision, sha)
            if reused:
                return reused
            version_id = uuid4().hex
            stamped = datetime.now(timezone.utc).isoformat()
            conn.execute("INSERT OR IGNORE INTO documents(doc_key,title) VALUES (?,?)", (key, title))
            conn.execute("""
                INSERT INTO versions(id,doc_key,title,revision,filename,format,sha,created)
                VALUES (?,?,?,?,?,?,?,?)
                """, (version_id, key, title, revision, filename, extension, sha, stamped))
            for i, passage in enumerate(passages, 1):
                cursor = conn.execute("""
                    INSERT INTO passages(id,version_id,heading,location,body) VALUES (?,?,?,?,?)
                    """, (f"{version_id}-{i}", version_id, passage.heading, passage.location, passage.text))
                conn.execute("""
                    INSERT INTO passage_search(rowid,body_tokens,heading_tokens,title_tokens) VALUES (?,?,?,?)
                    """, (cursor.lastrowid, " ".join(terms(passage.text)), " ".join(terms(passage.heading)),
                          " ".join(terms(f"{title} {revision}"))))
            conn.execute("UPDATE documents SET title=?,active_version=? WHERE doc_key=?", (title, version_id, key))
            return {**self._version(conn.execute(META + " WHERE v.id=?", (version_id,)).fetchone()), "reused": False}

    def _reused(self, conn, key, revision, sha):
        row = conn.execute(META + " WHERE v.doc_key=? AND v.revision=?", (key, revision)).fetchone()
        if row is None:
            return None
        if row["sha"] != sha:
            raise ResearchError("同名版本已登记了不同内容，请使用新版本号。", 409)
        return {**self._version(row), "reused": True}

    @staticmethod
    def _version(row):
        return {
            "id": row["id"], "title": row["title"], "version": row["revision"],
            "sha256": row["sha"], "format": row["format"],
            "filename": row["filename"], "createdAt": row["created"], "passages": row["passage_count"],
            "active": row["id"] == row["active_version"],
        }

    def documents(self):
        with self.connect(transaction="BEGIN") as conn:
            return [{"key": record["doc_key"], "title": record["title"],
                     "versions": [self._version(row) for row in conn.execute(
                         META + " WHERE v.doc_key=? ORDER BY v.rowid DESC", (record["doc_key"],))]}
                    for record in conn.execute("SELECT doc_key,title FROM documents ORDER BY doc_key")]

    def overview(self):
        with self.connect() as conn:
            row = conn.execute("""
                SELECT (SELECT count(*) FROM documents), (SELECT count(*) FROM versions),
                       (SELECT count(*) FROM passages)
                """).fetchone()
            return dict(zip(("documents", "versions", "passages"), row))

    def passage(self, ref):
        with self.connect() as conn:
            row = conn.execute(f"""
                SELECT {REF_COLUMNS} FROM passages p JOIN versions v ON v.id=p.version_id WHERE p.id=?
                """, (ref,)).fetchone()
        if row is None:
            raise ResearchError("未找到这条引文。", 404)
        return self.reference(row)

    @staticmethod
    def reference(row):
        return {"id": row["id"], "document": row["title"], "docKey": row["doc_key"], "version": row["revision"],
                "location": row["location"], "text": row["body"], "sha256": row["sha"],
                "filename": row["filename"], "heading": row["heading"]}

    def seed(self, directory):
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8-sig"))
        root = directory.resolve()
        for item in manifest["documents"]:
            source = (root / item["file"]).resolve()
            if not source.is_relative_to(root):
                raise ResearchError("演示来源必须位于语料目录内。")
            with source.open("rb") as file:
                data = file.read(MAX_BYTES + 1)
            self.ingest(item["key"], item["title"], item["version"], source.name, data)
        return self.overview()
