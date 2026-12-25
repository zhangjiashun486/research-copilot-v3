"""Lexical retrieval with a comparable FTS5 baseline and an evidence reranker."""

from collections import Counter
from math import log
import re
import unicodedata

from .documents import REF_COLUMNS
from .longform import LONG_MAX_CHARS, LONG_MAX_PASSAGES
from .text import (ResearchError, SPECIFIC_TARGET, focus_terms, quantity_pattern, query_terms,
                   supports_quantity, terms)


LIVE = re.compile(r"实时|此刻|现在.+源站|(?:源站|网站|官网).{0,36}(?:评分|点赞|评论量|库存)|right now|live score", re.I)
REVISION = re.compile(r"(?<![A-Za-z0-9.])v\d+(?:\.\d+)*(?![A-Za-z0-9.])", re.I)
OLDER = re.compile(r"老版本|旧版本|历史版本|previous version", re.I)
ASCII_NAME = re.compile(r"[a-z][a-z0-9-]{3,}")

# 相关度门槛。抽成模块常量，实验时只改这里，不必再抄一遍公式。
BODY_SHARE_MIN = 0.35
MATCHED_SHARE_MIN = 0.45
RUN_BODY_MIN = 0.28
FOCUS_MATCHED_MIN = 0.34


def compact(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def named_sources(conn, question):
    names = list(conn.execute("SELECT DISTINCT doc_key,title FROM versions"))
    asked = compact(question)
    matching = {row["doc_key"] for row in names
                if len(name := compact(row["title"])) >= 4 and name in asked}
    if matching:
        return tuple(sorted(matching))
    # Prefer distinctive Chinese title components over a shared product name.
    components = {row["doc_key"] for row in names
                  for part in re.split(r"[\s与·：:/]+", row["title"])
                  if not part.isascii() and len(token := compact(part)) >= 4 and token in asked}
    if components:
        return tuple(sorted(components))
    owners = {}
    for row in names:
        for token in ASCII_NAME.findall(row["title"].casefold()):
            owners.setdefault(token, set()).add(row["doc_key"])
    question_words = set(ASCII_NAME.findall(question.casefold()))
    # Shared product names narrow the current set, but do not identify a single history.
    return tuple(sorted({key for token in question_words for key in owners.get(token, ())}))


class Search:
    def __init__(self, library):
        self.library = library

    def question_scope(self, conn, question, version_ids):
        names = named_sources(conn, question)
        revisions = tuple(dict.fromkeys(REVISION.findall(question.casefold())))
        scope = self.scope(conn, version_ids, names, revisions)
        if not version_ids and OLDER.search(question) and (len(names) != 1 or len(revisions) != 1):
            return "0", ()
        return scope

    def article(self, question, version_ids, *, chunked=False):
        """Select a single version in one read transaction, in original reading order."""
        with self.library.connect(transaction="BEGIN") as conn:
            scope, params = self.question_scope(conn, question, version_ids)
            versions = conn.execute(f"SELECT id FROM versions v WHERE {scope} LIMIT 2", params).fetchall()
            if not versions:
                return []
            if len(versions) > 1:
                raise ResearchError("请先在文档库中选择一篇文章，点击“仅查此版”。")
            limit = LONG_MAX_PASSAGES + 1 if chunked else 301
            rows = conn.execute(f"""
                SELECT {REF_COLUMNS} FROM passages p JOIN versions v ON v.id=p.version_id
                WHERE p.version_id=? ORDER BY p.rowid LIMIT ?
            """, (versions[0]["id"], limit)).fetchall()
            chars = sum(len(row["body"]) + len(row["heading"]) for row in rows)
            if chunked and (len(rows) > LONG_MAX_PASSAGES or chars > LONG_MAX_CHARS):
                raise ResearchError(
                    "所选版本超过长文分块上限（1,500 段或 360,000 字符），请拆分文档后再生成。", 413)
            if not chunked and (len(rows) > 300 or chars > 48000):
                raise ResearchError("所选版本超过 48,000 字符或 300 段，请按章节导入后再生成。", 413)
            version_id = versions[0]["id"]
            return [{**self.library.reference(row), "_versionId": version_id} for row in rows]

    def retrieve(self, question, version_ids=None, strategy="hybrid", limit=6):
        q_terms = query_terms(question)
        if strategy not in {"baseline", "hybrid"}:
            raise ResearchError("未知检索策略。")
        with self.library.connect(transaction="BEGIN") as conn:
            query_scope, params = self.question_scope(conn, question, version_ids)
            if not q_terms:
                return []
            expression = " OR ".join(f'"{item}"' for item in q_terms)
            rows = conn.execute(f"""
                SELECT {REF_COLUMNS},v.id AS _version_id,bm25(passage_search) AS bm
                FROM passage_search
                JOIN passages p ON p.rowid=passage_search.rowid
                JOIN versions v ON v.id=p.version_id
                WHERE passage_search MATCH ? AND {query_scope}
                ORDER BY bm,p.rowid LIMIT 120
                """, (expression, *params)).fetchall()
        if not rows:
            return []
        options = [{**self.library.reference(row), "_versionId": row["_version_id"]} for row in rows]
        q_set = set(q_terms)
        focus = focus_terms(question)
        target = SPECIFIC_TARGET.search(question)
        required = set(query_terms(target[1])) if target else set()
        quantity = quantity_pattern(question)
        bodies = [set(terms(item["text"])) & q_set for item in options]
        counts = Counter(term for matches in bodies for term in matches)
        idf = {term: 1 + log((len(rows) + 1) / (counts.get(term, 0) + 1)) for term in q_terms}
        # Novel terms receive an ordinary missing-term penalty rather than unbounded weight.
        weight = {term: min(3.0, value) for term, value in idf.items()}
        full = sum(weight.values())
        question_pairs = set(zip(q_terms, q_terms[1:]))

        ranked = []
        for order, (item, body_terms) in enumerate(zip(options, bodies)):
            sequence = terms(item["text"])
            heading = set(terms(item["heading"])) & q_set
            identity = set(terms(f"{item['document']} {item['version']}")) & q_set
            matches = body_terms | heading
            body_share = sum(weight[t] for t in body_terms) / full
            matched_share = sum(weight[t] for t in matches | identity) / full
            run = len(question_pairs.intersection(zip(sequence, sequence[1:])))
            focus_hits = len(focus.intersection(body_terms))
            score = 0.56 * body_share + 0.29 * matched_share + min(0.13, 0.045 * run) + 0.02 / (1 + order)
            score += 0.07 * focus_hits / max(1, len(focus))
            relevant = len(body_terms) >= min(2, len(q_set)) and (
                (body_share >= BODY_SHARE_MIN and matched_share >= MATCHED_SHARE_MIN)
                or (run >= 2 and body_share >= RUN_BODY_MIN))
            if quantity is not None:
                matching_value = supports_quantity(item["text"], focus, quantity)
                relevant = matching_value and (relevant or (focus_hits >= 3 and matched_share >= FOCUS_MATCHED_MIN))
            if required:
                relevant = relevant and required.issubset(sequence)
            ranked.append({**item, "score": round(score, 4), "_relevant": relevant,
                           "_bodyShare": round(body_share, 4), "_matchedShare": round(matched_share, 4),
                           "_run": run, "_focusHits": focus_hits,
                           "_priority": score if strategy == "hybrid" else -order})
        ranked.sort(key=lambda item: -item["_priority"])
        return ranked[:limit]

    @staticmethod
    def scope(conn, ids, names=(), revisions=()):
        """Intersect pins and named constraints. Only qualified revisions reach history."""
        clauses = []
        params = []

        def include(column, values):
            placeholders = ",".join("?" for _ in values)
            params.extend(values)
            return f"{column} IN ({placeholders})"

        if ids is not None and ids != []:
            if not isinstance(ids, list) or len(ids) > 20 or any(
                    not isinstance(item, str) or not item or len(item) > 40 for item in ids):
                raise ResearchError("最多可指定 20 个有效的文档版本。")
            ids = list(dict.fromkeys(ids))
            pinned = include("v.id", ids)
            clauses.append(pinned)
            present = conn.execute(f"SELECT count(*) FROM versions v WHERE {pinned}", ids).fetchone()[0]
            if present != len(ids):
                raise ResearchError("至少一个指定文档版本不存在。")
        elif not (len(names) == 1 and revisions):
            clauses.append("v.id IN (SELECT active_version FROM documents)")

        if names:
            clauses.append(include("v.doc_key", names))
        if revisions:
            clauses.append(include("lower(v.revision)", revisions))
        return " AND ".join(clauses), tuple(params)
