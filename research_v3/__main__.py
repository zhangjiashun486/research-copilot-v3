"""Command line for serving, indexing and reproducing the document benchmark."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

from .answers import Research
from .demo import PUBLIC_ARTICLE_DEMO, REGRESSION_CORPUS, ROOT
from .dialogue import Conversations
from .documents import Library
from .evaluate import evaluate, load_questions, markdown
from .generation_eval import (DEFAULT_DATASET as GENERATION_DATASET, dataset_digest,
                              generation_markdown, load_dataset as load_generation_dataset,
                              run_generation_eval, select_cases)
from .local_model import LocalModel
from .generation import TASKS, DeepSeek, api_key
from .reattribution import reattribute_legacy, reattribution_markdown
from .server import serve
from .text import MAX_BYTES, ResearchError


QUESTIONS = ROOT / "benchmarks" / "questions.json"


def cli():
    parser = argparse.ArgumentParser(description="本地文档研究与证据核验")
    parser.add_argument("--db", type=Path, default=ROOT / ".runtime" / "research.sqlite3")
    commands = parser.add_subparsers(dest="command", required=True)

    web = commands.add_parser("serve")
    web.add_argument("--port", type=int, default=8771)
    examples = web.add_mutually_exclusive_group()
    examples.add_argument("--seed", action="store_true", help="将历史合成回归语料载入指定库（不是公开试读）")
    examples.add_argument("--demo", action="store_true", help="在临时库中试读公开 arXiv 论文的早期版与较新版（仅清单选页）")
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
    answer_mode = ask.add_mutually_exclusive_group()
    answer_mode.add_argument("--generate", choices=TASKS, help="将一个版本的文章发送到 DeepSeek 官方 API 生成带引文的回答")
    answer_mode.add_argument("--model")
    answer_mode.add_argument("--offline", action="store_true", help="强制只做本地离线摘录，不调用云端模型")
    ask.add_argument("--model-port", type=int, default=1235)
    ask.add_argument("--conversation-id", help="在这个已保存的对话中追加追问")
    commands.add_parser("conversations", help="列出最近的多轮对话")
    view = commands.add_parser("conversation", help="查看一个多轮对话的记录")
    view.add_argument("conversation_id")
    new = commands.add_parser("new-conversation", help="新建多轮对话并输出对话 ID")
    new.add_argument("--version-id")
    run = commands.add_parser("evaluate")
    run.add_argument("--questions", type=Path, default=QUESTIONS)
    run.add_argument("--json", type=Path)
    run.add_argument("--markdown", type=Path)
    generative = commands.add_parser(
        "evaluate-generation", help="用真实 DeepSeek 在陌生文章留出集上运行生成式评测")
    generative.add_argument("--dataset", type=Path, default=GENERATION_DATASET)
    generative.add_argument("--json", type=Path)
    generative.add_argument("--markdown", type=Path)
    generative.add_argument("--workers", type=int, default=4)
    generative.add_argument("--retries", type=int, default=2)
    generative.add_argument("--limit", type=int, help="只运行前 N 个案例，用于小规模烟测")
    generative.add_argument("--case", action="append", dest="case_ids", help="只运行指定案例，可重复")
    generative.add_argument("--dry-run", action="store_true", help="只校验并列出选择范围，不调用模型")
    reattribute = commands.add_parser(
        "reattribute-generation", help="把旧 schema 1 报告重归因并套用 v2 原子 rubric，不调用模型")
    reattribute.add_argument("--report", type=Path, required=True)
    reattribute.add_argument("--dataset", type=Path, default=GENERATION_DATASET)
    reattribute.add_argument("--json", type=Path)
    reattribute.add_argument("--markdown", type=Path)
    return parser.parse_args()


def write_report(path, value):
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8", newline="\n")


def evaluate_fresh(args):
    with TemporaryDirectory() as tmp:
        library = Library(Path(tmp) / "eval.sqlite3")
        library.seed(REGRESSION_CORPUS)
        result = evaluate(library, load_questions(args.questions))
        write_report(args.json, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        write_report(args.markdown, markdown(result))
        return {key: {metric: value for metric, value in score.items() if metric != "cases"}
                for key, score in result.items()}


def evaluate_generation(args):
    dataset = load_generation_dataset(args.dataset)
    selected = select_cases(dataset, limit=args.limit, case_ids=args.case_ids)
    by_group, by_suite = {}, {}
    for case in selected:
        by_group[case["group"]] = by_group.get(case["group"], 0) + 1
        by_suite[case["suite"]] = by_suite.get(case["suite"], 0) + 1
    if args.dry_run:
        return {"dryRun": True, "dataset": {
                    "name": dataset["name"], "sha256": dataset_digest(args.dataset),
                    "documents": len(dataset["documents"]), "definedCases": len(dataset["cases"]),
                    "selectedCases": len(selected)},
                "byGroup": by_group, "bySuite": by_suite}
    if not isinstance(args.workers, int) or not 1 <= args.workers <= 32:
        raise ResearchError("--workers 必须是 1 至 32 的整数。")
    if not isinstance(args.retries, int) or not 0 <= args.retries <= 10:
        raise ResearchError("--retries 必须是 0 至 10 的整数。")
    key = api_key()
    if not key:
        raise ResearchError("未配置 DeepSeek API 密钥，无法运行生成式评测。", 409)
    report = run_generation_eval(
        dataset, lambda: DeepSeek(key), workers=args.workers, retries=args.retries,
        limit=args.limit, case_ids=args.case_ids, dataset_path=args.dataset)
    write_report(args.json, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    write_report(args.markdown, generation_markdown(report))
    return {"dataset": report["dataset"], "settings": report["settings"], "summary": report["summary"]}


def reattribute_generation(args):
    report = json.loads(args.report.read_text(encoding="utf-8"))
    dataset = load_generation_dataset(args.dataset)
    result = reattribute_legacy(report, dataset)
    write_report(args.json, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    write_report(args.markdown, reattribution_markdown(result))
    return {"legacy": result["legacyOutcomeClasses"],
            "atomicRubricAudit": result["atomicRubricOnPositiveRecordedAnswerTexts"],
            "recoveredRows": [item["id"] for item in result["legacyRubricFailuresRecoveredByAtomic"]],
            "remainingRows": [item["id"] for item in result["legacyRubricFailuresRemainingOnRecordedAnswerTexts"]]}


def main():
    args = cli()
    try:
        if args.command == "evaluate-generation":
            result = evaluate_generation(args)
        elif args.command == "reattribute-generation":
            result = reattribute_generation(args)
        elif args.command == "evaluate":
            result = evaluate_fresh(args)
        else:
            if args.command in {"serve", "ask"}:
                local = LocalModel(args.model, args.model_port) if args.model else None
            if args.command == "serve" and args.demo:
                with TemporaryDirectory() as tmp:
                    library = Library(Path(tmp) / "article.sqlite3")
                    library.seed(PUBLIC_ARTICLE_DEMO)
                    return serve(library, args.port, local, article_demo=True)
            library = Library(args.db)
            if args.command == "serve":
                if args.seed:
                    library.seed(REGRESSION_CORPUS)
                return serve(library, args.port, local)
            if args.command == "seed":
                result = library.seed(REGRESSION_CORPUS)
            elif args.command == "index":
                with args.file.open("rb") as source:
                    result = library.ingest(args.key, args.title, args.version, args.file.name,
                                            source.read(MAX_BYTES + 1))
            elif args.command == "conversations":
                result = Conversations(library).list()
            elif args.command == "conversation":
                result = Conversations(library).get(args.conversation_id)
            elif args.command == "new-conversation":
                result = Conversations(library).create(args.version_id)
            else:
                # Only an explicit --generate request opts into the remote service.
                # A stored key alone must not turn an ordinary local lookup into cloud use.
                key = api_key() if args.generate else None
                research = Research(library, local, DeepSeek(key) if key else None)
                mode = args.generate or ("model" if args.model else "extract")
                result = research.ask(args.question, mode=mode, version_ids=args.version_id,
                                      conversation_id=args.conversation_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ResearchError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
