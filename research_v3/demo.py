"""Read optional article and regression fixtures, preserving legacy references."""

import hashlib
import json
from pathlib import Path

from .text import MAX_BYTES, ResearchError


ROOT = Path(__file__).resolve().parents[1]
ARTICLE_DEMO = ROOT / "article_demo"
PUBLIC_ARTICLE_DEMO = ROOT / "public_article_demo"
REGRESSION_CORPUS = ROOT / "demo_corpus"


def move_snapshot(conn, item, data):
    """Keep version and citation IDs stable when a demo document gets its own key."""
    previous = item["previousKey"]
    key = item["key"]
    old = conn.execute("""
        SELECT id FROM versions
        WHERE doc_key=? AND revision=? AND title=? AND filename=? AND sha=?
    """, (previous, item["version"], item["title"], item["file"], hashlib.sha256(data).hexdigest())).fetchone()
    if not old:
        return
    if conn.execute("SELECT 1 FROM documents WHERE doc_key=?", (key,)).fetchone():
        raise ResearchError(f"演示文档 {key} 已存在，无法安全迁移旧引文。", 409)

    conn.execute("INSERT INTO documents(doc_key,title,active_version) VALUES (?,?,?)",
                 (key, item["title"], old["id"]))
    conn.execute("UPDATE versions SET doc_key=? WHERE id=?", (key, old["id"]))
    # A partial earlier seed can have the moved snapshot as the active version.
    remaining = conn.execute("SELECT id,title FROM versions WHERE doc_key=? ORDER BY rowid DESC LIMIT 1",
                             (previous,)).fetchone()
    if remaining:
        conn.execute("UPDATE documents SET active_version=?,title=? WHERE doc_key=? AND active_version=?",
                     (remaining["id"], remaining["title"], previous, old["id"]))
    else:
        conn.execute("DELETE FROM documents WHERE doc_key=?", (previous,))


def read_manifest(directory):
    return json.loads((directory / "manifest.json").read_text(encoding="utf-8-sig"))


def format_pages(pages):
    """Render an explicit selection without renumbering its original PDF pages."""
    runs = []
    for page in pages:
        if runs and page == runs[-1][1] + 1:
            runs[-1][1] = page
        else:
            runs.append([page, page])
    ranges = (f"{run[0]}–{run[1]}" if run[0] != run[1]
              else str(run[0]) for run in runs)
    return "第 " + "、".join(ranges) + " 页"


def demo_entries(directory):
    root = directory.resolve()
    manifest = read_manifest(root)
    for item in manifest["documents"]:
        source = (root / item["file"]).resolve()
        if not source.is_relative_to(root):
            raise ResearchError("演示来源必须位于语料目录内。")
        with source.open("rb") as file:
            data = file.read(MAX_BYTES + 1)
        yield item, source, data
