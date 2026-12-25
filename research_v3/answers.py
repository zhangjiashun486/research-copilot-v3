"""Answer from retrieved passages and reject fabricated model citations."""

import re

from .dialogue import Conversations
from .evidence import relation_sources
from .generation import TASKS, validate_generated
from .longform import generate_long
from .search import LIVE, OLDER, Search
from .text import ResearchError, focus_terms, quantity_pattern, query_terms, quote_options, supports_quantity, terms


LINK = re.compile(r"\[[^\]\n]{1,180}\]\([^\n)]+\)")
NAVIGATION = re.compile(r".{0,8}(?:见|参阅|参考|查看|链接)")
LOCATION_QUESTION = re.compile(r"地址|链接|在哪|路径|下载|\burl\b", re.I)

# 证据取用策略：top1 只看第 1 名；top3 在前三名里取第一个判定为相关的。
GATES = ("top1", "top3")
SINGLE_MAX_PASSAGES = 300
SINGLE_MAX_CHARS = 48000



def choose_excerpt(evidence, question):
    text = evidence["text"]
    tokens = set(query_terms(question))
    focus = focus_terms(question)
    quantity = quantity_pattern(question)
    # Keep a whole paragraph or list item in the canonical indexed text.
    eligible = quote_options(text)
    if not eligible:
        return None
    if quantity is not None:
        eligible = [value for value in eligible if supports_quantity(value, focus, quantity)]
        if not eligible:
            return None
    def priority(value):
        observed = set(terms(value))
        score = len(tokens.intersection(observed)) + 2 * len(focus.intersection(observed))
        if LINK.search(value) and not LOCATION_QUESTION.search(question):
            remaining = LINK.sub("", value).strip(" \t。：。.")
            if not remaining or NAVIGATION.fullmatch(remaining):
                score -= 6
        return score, min(len(value), 150)
    best = max(eligible, key=priority)
    return best


def citation(source, excerpt):
    return {"id": source["id"], "document": source["document"], "docKey": source["docKey"],
            "version": source["version"], "location": source["location"], "quote": excerpt}


def selectable_sources(ranked, question):
    quantity = quantity_pattern(question)
    focus = focus_terms(question)
    sources = []
    remaining = 2400
    for item in ranked:
        if not item["_relevant"]:
            continue
        eligible = [span for span in quote_options(item["text"])
                    if quantity is None or supports_quantity(span, focus, quantity)]
        preferred = choose_excerpt(item, question)
        eligible.sort(key=lambda span: span != preferred)
        options = []
        for span in eligible[:4]:
            if len(span) <= min(remaining, 560):
                options.append(span)
                remaining -= len(span)
        if options:
            sources.append({**item, "quoteOptions": options})
        if len(sources) == 4:
            break
    return sources


def validate_draft(draft, allowed):
    if not isinstance(draft, dict) or set(draft) != {"claims"} or not isinstance(draft["claims"], list):
        raise ValueError("模型返回的结构不符合要求。")
    if len(draft["claims"]) > 3:
        raise ValueError("模型返回了过多回答。")
    sources = {item["id"]: item for item in allowed}
    result = []
    seen_texts = set()
    for claim in draft["claims"]:
        if not isinstance(claim, dict) or set(claim) != {"text", "citations"}:
            raise ValueError("回答项的结构不正确。")
        text, refs = claim["text"], claim["citations"]
        if not isinstance(text, str) or not 8 <= len(text) <= 1000 or not isinstance(refs, list) or not 1 <= len(refs) <= 3:
            raise ValueError("每条回答需要原话和至少一条引用。")
        if text in seen_texts:
            raise ValueError("模型返回了重复回答。")
        checked = []
        kept = set()
        for ref in refs:
            if not isinstance(ref, dict) or set(ref) != {"id", "quote"}:
                raise ValueError("引用格式不正确。")
            ref_id, quote = ref["id"], ref["quote"]
            if not isinstance(ref_id, str) or ref_id not in sources or ref_id in kept:
                raise ValueError("引用不属于本次证据，或重复使用了同一引用。")
            source = sources[ref_id]
            if (not isinstance(quote, str) or quote not in source["quoteOptions"]
                    or quote not in source["text"] or text != quote):
                raise ValueError("请逐字使用已提供的完整引文段落，保留原文的适用条件。")
            checked.append(citation(source, quote))
            kept.add(ref_id)
        result.append({"text": text, "citations": checked})
        seen_texts.add(text)
    return result


class Research:
    def __init__(self, library, local_model=None, generator=None):
        self.search = Search(library)
        self.local_model = local_model
        self.generator = generator
        self.conversations = Conversations(library)

    @staticmethod
    def pick(found, gate):
        window = found[:1] if gate == "top1" else found[:3]
        for item in window:
            if item["_relevant"] and len(item["text"]) >= 8:
                return item
        return None

    def conversation_context(self, conversation_id, version_ids):
        if conversation_id is None:
            return version_ids, []
        conversation = self.conversations.get(conversation_id)
        bound = conversation["versionId"]
        if bound:
            if version_ids and (not isinstance(version_ids, list)
                                or list(dict.fromkeys(version_ids)) != [bound]):
                raise ResearchError("同一对话只能追问一个文档版本；切换版本请新建对话。", 409)
            version_ids = [bound]
        return version_ids, self.conversations.history(conversation_id)

    def record_turn(self, conversation_id, question, mode, report):
        turn_id = self.conversations.append(conversation_id, question, mode, report)
        bound = self.conversations.get(conversation_id)["versionId"]
        report.update(conversationId=conversation_id, turnId=turn_id)
        if bound:
            report["versionId"] = bound
        return report

    def generate(self, question, mode, version_ids, *, conversation_id=None, history=()):
        if self.generator is None:
            raise ResearchError("未配置 DeepSeek API 密钥。", 409)
        report = {"mode": mode, "question": question, "claims": [], "evidence": [],
                  "status": "insufficient", "decision": "unavailable", "modelInvoked": False,
                  "reason": "所选版本没有足够的文章内容。"}
        sources = self.search.article(question, version_ids, chunked=True)
        if sources and conversation_id is not None:
            self.conversations.bind(conversation_id, sources[0]["_versionId"])
        if not sources or (mode == "synthesis" and len(sources) < 2):
            return report
        report["modelInvoked"] = True
        if len(sources) > SINGLE_MAX_PASSAGES or sum(
                len(source["text"]) + len(source["heading"]) for source in sources) > SINGLE_MAX_CHARS:
            try:
                result, metadata = generate_long(self.generator, mode, question, sources, history=history)
            except ValueError as error:
                report.update(status="rejected", decision="invalid",
                              failureKind=getattr(error, "kind", "protocol"),
                              validationError=str(error), reason=str(error))
                return report
            report["generation"] = metadata
        else:
            report["generation"] = {"strategy": "single_pass", "sourcePassages": len(sources), "modelCalls": 1}
            draft = (self.generator(mode, question, sources, history=history) if history
                     else self.generator(mode, question, sources))
            try:
                result = validate_generated(draft, sources, mode)
            except ValueError as error:
                report.update(status="rejected", decision="invalid",
                              failureKind=getattr(error, "kind", "protocol"),
                              validationError=str(error), reason=str(error))
                return report
        if result["decision"] == "answer":
            report.update(status="answered", decision="answer", claims=result["claims"],
                          reason="AI 生成，引用已定位。请对照原文核实结论。")
        elif result["decision"] == "abstain":
            source = result.get("abstainSource", "model")
            if source == "no_extracted_notes":
                reason = "各分块没有提取到与问题相关的原文笔记。"
            else:
                reason = {
                    "insufficient_evidence": "模型明确拒答：原文没有足够的信息支持回答。",
                    "out_of_scope": "模型明确拒答：问题超出原文范围。",
                    "conflicting_evidence": "模型明确拒答：原文证据存在冲突。",
                }.get(result["reason"], "模型明确拒答。")
            report.update(status="insufficient", decision="abstain", claims=[],
                          abstainReason=result["reason"], abstainSource=source, reason=reason)
        else:
            raise ValueError("生成器返回了未知的 decision。")
        return report

    def _offline_attempt(self, question, working, mode, version_ids, strategy, gate):
        found = self.search.retrieve(working, version_ids, strategy)
        evidence = [{key: value for key, value in item.items() if not key.startswith("_")} for item in found]
        report = {"question": question, "mode": mode, "status": "insufficient", "claims": [], "evidence": evidence,
                  "modelInvoked": False, "reason": "现有文档没有足够匹配的原文。"}
        if LIVE.search(question):
            report["reason"] = "资料库保存的是文档快照，无法确认实时状态。"
            return report
        if not found and not version_ids and OLDER.search(question):
            report["reason"] = "未匹配到历史原文，请核对文档名称和版本，或在文档库中固定版本。"
            return report
        if gate not in GATES:
            raise ResearchError("未知的证据取用策略。")
        related = relation_sources(working, found)
        if related == []:
            return report
        chosen = self.pick(found, gate) if related is None else related[0]
        if chosen is None:
            return report
        if mode == "extract":
            excerpt = chosen["quoteOptions"][0] if related else choose_excerpt(chosen, working)
            if excerpt is None:
                return report
            report.update(status="answered", reason="根据匹配到的原文摘录。",
                          claims=[{"text": excerpt, "citations": [citation(chosen, excerpt)]}],
                          _versionId=chosen["_versionId"])
            return report
        allowed = (selectable_sources(found, working) if related is None else
                   [item for item in related if len(item["quoteOptions"][0]) <= 560])
        if not allowed:
            report["reason"] = "没有足够短且完整的匹配段落可交给本地模型；可改用离线摘录。"
            return report
        report["modelInvoked"] = True
        try:
            draft = self.local_model(question, allowed)
            claims = validate_draft(draft, allowed)
        except ValueError as error:
            report.update(status="rejected", reason=str(error))
            return report
        if claims:
            report.update(status="answered", reason="回答和引文已逐字核对。", claims=claims,
                          _versionId=chosen["_versionId"])
        else:
            report["reason"] = "模型没有从所给材料中找到可逐字引用的回答。"
        return report

    def offline(self, question, mode, version_ids, strategy, gate, history):
        # Prefer the current question on its own.  Prepending an older question
        # dilutes term coverage for an explicit follow-up, so only retry with
        # that context when the standalone question cannot be supported.
        report = self._offline_attempt(question, question, mode, version_ids, strategy, gate)
        if report["status"] == "answered":
            return report
        prior = next((turn["question"].strip() for turn in reversed(history)
                      if turn.get("status") == "answered" and isinstance(turn.get("question"), str)
                      and turn["question"].strip()), "")
        if not prior:
            return report
        contextual = self._offline_attempt(question, f"{prior} {question}", mode, version_ids, strategy, gate)
        return contextual if contextual["status"] == "answered" else report

    def ask(self, question, *, mode=None, version_ids=None, strategy="hybrid", gate="top1",
            conversation_id=None):
        question = question.strip() if isinstance(question, str) else ""
        if mode is None:
            # Reading words already in the local library is always the default.
            # Cloud generation is opt-in per request, even when a key is installed.
            mode = "extract"
        if isinstance(mode, str) and mode in TASKS:
            if not 1 <= len(question) <= 500:
                raise ResearchError("请输入 1 至 500 个字符的问题。")
            version_ids, history = self.conversation_context(conversation_id, version_ids)
            report = self.generate(question, mode, version_ids, conversation_id=conversation_id, history=history)
            return self.record_turn(conversation_id, question, mode, report) if conversation_id is not None else report
        if not 4 <= len(question) <= 500:
            raise ResearchError("请输入 4 至 500 个字符的问题。")
        if not isinstance(mode, str) or mode not in {"extract", "model"}:
            raise ResearchError("请选择离线摘录或本地模型。")
        if mode == "model" and self.local_model is None:
            raise ResearchError("本次服务未配置本地模型，可使用离线摘录。", 409)
        version_ids, history = self.conversation_context(conversation_id, version_ids)
        report = self.offline(question, mode, version_ids, strategy, gate, history)
        if conversation_id is None:
            return report
        bound = report.pop("_versionId", None)
        if bound:
            self.conversations.bind(conversation_id, bound)
        return self.record_turn(conversation_id, question, mode, report)
