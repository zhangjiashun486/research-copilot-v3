"""Command line for serving, indexing and reproducing the document benchmark."""

import argparse
import json
from pathlib import Path
from uuid import uuid4
import sys

from .answers import Research
from .documents import Library
from .evaluate import evaluate, load_questions, markdown
from .local_model import LocalModel
from .server import DEMO, QUESTIONS, ROOT, serve
from .text import MAX_BYTES, ResearchError


def cli():
    parser = argparse.ArgumentParser(description="本地文档研究与证据核验")
    parser.add_argument("--db", type=Path, default=ROOT / ".runtime" / "research.sqlite3")
    commands = parser.add_subparsers(dest="command", required=True)

    web = commands.add_parser("serve")
    web.add_argument("--port", type=int, default=8771)
    web.add_argument("--seed", action="store_true")
    web.add_argument("--model")
    web.add_argument("--model-port", type=int, default=1235)

    commands.add_parser("seed")
    load = commands.add_parser("index")
    load.add_argument("--key", required=True)
    load.add_argument("--title", required=True)
    load.add_argument("--version", required=True)
    load.add_argument("file", type=Path)

    ask = commands.add_parser("ask")
    ask.add_argument("question")
    ask.add_argument("--version-id", action="append")
    ask.add_argument("--model")
    ask.add_argument("--model-port", type=int, default=1235)
    run = commands.add_parser("evaluate")
    run.add_argument("--questions", type=Path, default=QUESTIONS)
    run.add_argument("--json", type=Path)
    run.add_argument("--markdown", type=Path)
    return parser.parse_args()


def write_report(path, value):
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8", newline="\n")


def evaluate_fresh(args):
    work = ROOT / ".runtime" / f"eval-{uuid4().hex}.sqlite3"
    try:
        library = Library(work)
        library.seed(DEMO)
        result = evaluate(library, load_questions(args.questions))
        write_report(args.json, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        write_report(args.markdown, markdown(result))
        return {key: {metric: value for metric, value in score.items() if metric != "cases"}
                for key, score in result.items()}
    finally:
        for suffix in ("", "-wal", "-shm"):
            work.with_name(work.name + suffix).unlink(missing_ok=True)


def main():
    args = cli()
    try:
        if args.command == "evaluate":
            result = evaluate_fresh(args)
        else:
            library = Library(args.db)
            if args.command in {"serve", "ask"}:
                local = LocalModel(args.model, args.model_port) if args.model else None
            if args.command == "serve":
                if args.seed:
                    library.seed(DEMO)
                return serve(library, args.port, local)
            if args.command == "seed":
                result = library.seed(DEMO)
            elif args.command == "index":
                with args.file.open("rb") as source:
                    result = library.ingest(args.key, args.title, args.version, args.file.name,
                                            source.read(MAX_BYTES + 1))
            else:
                result = Research(library, local).ask(args.question, mode="model" if local else "extract",
                                                       version_ids=args.version_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ResearchError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
