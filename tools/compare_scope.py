"""用临时库对比同一篇文章的两版，也可传入演示语料问题检查文档归属。"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research_v3.demo import ARTICLE_DEMO, REGRESSION_CORPUS
from research_v3.documents import Library
from research_v3.search import Search


def show(label, rows):
    print(f"{label}：{len(rows)} 条候选")
    for row in rows[:3]:
        print(f"  {row['docKey']} / {row['version']} / {row['location']}  {row['text'][:60]}")


def compare(library):
    library.seed(ARTICLE_DEMO)
    current = next(v for v in library.documents()[0]["versions"] if v["active"])
    search = Search(library)
    question = "缓存实验 V1 的样本量是多少次请求？"
    show("默认查当前版", search.retrieve("缓存实验的样本量是多少次请求？"))
    show("问题点名历史版", search.retrieve(question))
    show("固定 V2 又提问 V1", search.retrieve(question, [current["id"]]))


def main():
    with TemporaryDirectory() as tmp:
        library = Library(Path(tmp) / "scope.sqlite3")
        if len(sys.argv) == 1:
            compare(library)
        else:
            library.seed(REGRESSION_CORPUS)
            question = " ".join(sys.argv[1:])
            show(question, Search(library).retrieve(question))


if __name__ == "__main__":
    main()
