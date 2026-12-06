"""对照实验：同一个问题，在「默认范围」和「点名版本」下分别检索到什么。

用法：
    python -X utf8 -B tools/compare_scope.py "TapTap 游戏目录 V2 在导入读取期间文件发生变化会怎么处理？"

它只读 demo_corpus，建临时库，跑完即删，不改任何数据。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research_v3.documents import Library          # noqa: E402
from research_v3.search import REVISION, Search     # noqa: E402


def show(title, found):
    print(f"\n{title}：{len(found)} 条")
    for rank, item in enumerate(found[:3], 1):
        print(f"  第{rank}名  {item['version']} / {item['location']}  "
              f"score={item['score']}  相关={item['_relevant']}")
        print(f"        {item['text'][:60]}…")


def main():
    question = " ".join(sys.argv[1:]) or "TapTap 游戏目录 V2 在导入读取期间文件发生变化会怎么处理？"
    work = ROOT / ".runtime" / "compare-scope.sqlite3"
    work.parent.mkdir(exist_ok=True)
    if work.exists():
        work.unlink()
    library = Library(work)
    library.seed(ROOT / "demo_corpus")
    search = Search(library)

    print(f"问题：{question}")
    print(f"问题里点名的版本：{REVISION.findall(question.casefold()) or '（没写）'}")

    show("默认范围（各文档的当前版本）", search.retrieve(question, None, "hybrid"))

    with library.connect(transaction="BEGIN") as conn:
        revisions = tuple(dict.fromkeys(REVISION.findall(question.casefold())))
        if not revisions:
            print("\n问题里没写版本号，没有第二个范围可对照。")
        else:
            labels = ",".join("?" for _ in revisions)
            rows = conn.execute(
                f"SELECT id, doc_key, revision FROM versions WHERE lower(revision) IN ({labels})",
                revisions).fetchall()
            ids = [row["id"] for row in rows]
            labels_text = ", ".join("%s/%s" % (row["doc_key"], row["revision"]) for row in rows)
            print(f"\n点名版本对应的版本行：{labels_text or '（不存在）'}")
            if ids:
                show("点名版本（把问题里的版本指定为范围）", search.retrieve(question, ids, "hybrid"))
    work.unlink()


if __name__ == "__main__":
    main()
