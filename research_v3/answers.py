"""Answer from retrieved passages and reject fabricated model citations."""

import re

from .evidence import relation_sources
from .search import LIVE, Search
from .text import ResearchError, focus_terms, quantity_pattern, query_terms, quote_options, supports_quantity, terms


LINK = re.compile(r"\[[^\]\n]{1,180}\]\([^\n)]+\)")
NAVIGATION = re.compile(r".{0,8}(?:见|参阅|参考|查看|链接)")
LOCATION_QUESTION = re.compile(r"地址|链接|在哪|路径|下载|\burl\b", re.I)
OLDER = re.compile(r"老版本|旧版本|历史版本|previous version", re.I)

# 证据取用策略：top1 只看第 1 名；top3 在前三名里取第一个判定为相关的。
GATES = ("top1", "top3")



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
    def __init__(self, library, local_model=None):
        self.search = Search(library)
        self.local_model = local_model

    @staticmethod
    def pick(found, gate):
        window = found[:1] if gate == "top1" else found[:3]
        for item in window:
            if item["_relevant"] and len(item["text"]) >= 8:
                return item
        return None

    def ask(self, question, *, mode="extract", version_ids=None, strategy="hybrid", gate="top1"):
        question = question.strip() if isinstance(question, str) else ""
        if not 4 <= len(question) <= 500:
            raise ResearchError("请输入 4 至 500 个字符的问题。")
        if not isinstance(mode, str) or mode not in {"extract", "model"}:
            raise ResearchError("请选择离线摘录或本地模型。")
        if mode == "model" and self.local_model is None:
            raise ResearchError("本次服务未配置本地模型，可使用离线摘录。", 409)
        found = self.search.retrieve(question, version_ids, strategy)
        evidence = [{key: value for key, value in item.items() if not key.startswith("_")} for item in found]
        report = {"question": question, "mode": mode, "status": "insufficient", "claims": [], "evidence": evidence,
                  "modelInvoked": False, "reason": "现有文档没有足够匹配的原文。"}
        if LIVE.search(question):
            report["reason"] = "资料库保存的是文档快照，无法确认实时状态。"
            return report
        if not version_ids and OLDER.search(question):
            report["reason"] = "请先固定要核对的历史版本。"
            return report
        if gate not in GATES:
            raise ResearchError("未知的证据取用策略。")
        related = relation_sources(question, found)
        if related == []:
            return report
        chosen = self.pick(found, gate) if related is None else related[0]
        if chosen is None:
            return report
        if mode == "extract":
            excerpt = chosen["quoteOptions"][0] if related else choose_excerpt(chosen, question)
            if excerpt is None:
                return report
            report.update(status="answered", reason="根据匹配到的原文摘录。",
                          claims=[{"text": excerpt, "citations": [citation(chosen, excerpt)]}])
            return report
        allowed = (selectable_sources(found, question) if related is None else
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
            report.update(status="answered", reason="回答和引文已逐字核对。", claims=claims)
        else:
            report["reason"] = "模型没有从所给材料中找到可逐字引用的回答。"
        return report
