"""Persistent, version-bound dialogue turns for follow-up questions.

The transcript is context, not a new source of evidence.  The answer pipeline
therefore keeps its citations bound to passages of one immutable version.
"""

from datetime import datetime, timezone
import json
import re
from uuid import uuid4

from .text import ResearchError


CONVERSATION_ID = re.compile(r"[0-9a-f]{32}\Z")
EMPTY_TITLE = "新对话"


def _stamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _title_from(question):
    compact = " ".join(question.split())
    return compact if len(compact) <= 48 else compact[:47] + "…"


class Conversations:
    def __init__(self, library):
        self.library = library

    @staticmethod
    def _row(conn, conversation_id):
        if not isinstance(conversation_id, str) or not CONVERSATION_ID.fullmatch(conversation_id):
            raise ResearchError("未找到该对话，请新建对话。", 404)
        row = conn.execute("SELECT id,title,version_id,created,updated FROM conversations WHERE id=?",
                           (conversation_id,)).fetchone()
        if row is None:
            raise ResearchError("未找到该对话，请新建对话。", 404)
        return row

    @staticmethod
    def _detail(conn, row):
        result = {"id": row["id"], "title": row["title"], "versionId": row["version_id"],
                  "createdAt": row["created"], "updatedAt": row["updated"], "turns": []}
        for turn in conn.execute("""
            SELECT id,question,mode,result,created FROM turns WHERE conversation_id=? ORDER BY id
        """, (row["id"],)):
            report = json.loads(turn["result"])
            report.update(conversationId=row["id"], turnId=turn["id"])
            if row["version_id"]:
                report["versionId"] = row["version_id"]
            result["turns"].append({"id": turn["id"], "question": turn["question"], "mode": turn["mode"],
                                    "createdAt": turn["created"], "result": report})
        return result

    def create(self, version_id=None):
        with self.library.connect(transaction="BEGIN IMMEDIATE") as conn:
            if version_id is not None:
                if not isinstance(version_id, str) or conn.execute(
                        "SELECT 1 FROM versions WHERE id=?", (version_id,)).fetchone() is None:
                    raise ResearchError("所选文档版本不存在。", 404)
            stamp = _stamp()
            conversation_id = uuid4().hex
            conn.execute("""
                INSERT INTO conversations(id,title,version_id,created,updated) VALUES (?,?,?,?,?)
            """, (conversation_id, EMPTY_TITLE, version_id, stamp, stamp))
            return self._detail(conn, self._row(conn, conversation_id))

    def get(self, conversation_id):
        with self.library.connect(transaction="BEGIN") as conn:
            return self._detail(conn, self._row(conn, conversation_id))

    def list(self, limit=20):
        with self.library.connect(transaction="BEGIN") as conn:
            return [
                {"id": row["id"], "title": row["title"], "versionId": row["version_id"],
                 "createdAt": row["created"], "updatedAt": row["updated"], "turnCount": row["turn_count"]}
                for row in conn.execute("""
                    SELECT c.id,c.title,c.version_id,c.created,c.updated,count(t.id) AS turn_count
                    FROM conversations c LEFT JOIN turns t ON t.conversation_id=c.id
                    GROUP BY c.id ORDER BY c.updated DESC,c.rowid DESC LIMIT ?
                """, (limit,))
            ]

    def history(self, conversation_id, limit=12):
        """Return a bounded chronological slice of this conversation's turns."""
        if conversation_id is None:
            return []
        with self.library.connect(transaction="BEGIN") as conn:
            row = self._row(conn, conversation_id)
            rows = conn.execute("""
                SELECT result FROM turns WHERE conversation_id=? ORDER BY id DESC LIMIT ?
            """, (conversation_id, limit)).fetchall()
            reports = []
            for turn in reversed(rows):
                report = json.loads(turn["result"])
                report.update(conversationId=row["id"])
                if row["version_id"]:
                    report["versionId"] = row["version_id"]
                reports.append(report)
            return reports

    def bind(self, conversation_id, version_id):
        if conversation_id is None:
            return None
        with self.library.connect(transaction="BEGIN IMMEDIATE") as conn:
            row = self._row(conn, conversation_id)
            if row["version_id"] is not None and row["version_id"] != version_id:
                raise ResearchError("同一对话只能追问一个文档版本；切换版本请新建对话。", 409)
            if row["version_id"] is None:
                if conn.execute("SELECT 1 FROM versions WHERE id=?", (version_id,)).fetchone() is None:
                    raise ResearchError("所选文档版本不存在。", 404)
                conn.execute("UPDATE conversations SET version_id=?,updated=? WHERE id=?",
                             (version_id, _stamp(), conversation_id))
            return version_id

    def append(self, conversation_id, question, mode, report):
        with self.library.connect(transaction="BEGIN IMMEDIATE") as conn:
            row = self._row(conn, conversation_id)
            stamp = _stamp()
            cursor = conn.execute("""
                INSERT INTO turns(conversation_id,question,mode,result,created) VALUES (?,?,?,?,?)
            """, (conversation_id, question, mode, json.dumps(report, ensure_ascii=False), stamp))
            title = _title_from(question) if row["title"] == EMPTY_TITLE else row["title"]
            conn.execute("UPDATE conversations SET title=?,updated=? WHERE id=?", (title, stamp, conversation_id))
            return cursor.lastrowid
