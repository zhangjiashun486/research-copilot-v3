"""Evidence requirements for narrowly recognized relationship questions."""

import re

from .text import quote_options


REPLAY_QUESTION = re.compile(r"重试|重放|重复提交")
FIRST_RESULT = re.compile(r"首次|第一次|原先|当时")
CURRENT_RESULT = re.compile(r"当前|最新|现在")
REPLAY_RESULT = re.compile(
    r"(?:原键|同一键|同键|相同的键|幂等键|预约键)"
    r"[^，。,；！？!?;]{0,14}(?:相同|一致|同)(?:的)?(?:输入|参数|请求体)"
    r"[^，。,；！？!?;]{0,14}(?:返回|重放)(?:的|原样)?"
    r"(?:首次|第一次|原先|当时的)[^，。,；！？!?;]{0,12}(?:结果|响应|状态|HELD)",
)
CURRENT_QUERY = re.compile(
    r"^(?:当前状态(?:可|可以)?(?:通过|用|由)(?:\s*GET\b|查询接口)"
    r"|(?:GET\b|查询接口)(?:可|可以|用于|能)?(?:读取|获取|查询|取得|返回)当前状态)",
    re.I,
)
NEGATED = re.compile(r"不会|并不|不再|不能|不返回|从不|无需|禁止|未定义")
IDENTIFIER_QUESTION = re.compile(
    r"(?P<name>[\u3400-\u9fff]{2,16})\s*(?P<kind>ID|编号|标识符)\s*(?:是)?"
    r"(?:怎么来的?|如何生成|怎么生成|从哪(?:里)?来|怎么得到|如何分配)[的？?\s]*$",
    re.I,
)
CLAUSE_START = r"(?:^|[。！？；，.!?;,:：\n])\s*(?:[-*]\s*)?"
CLAUSE_END = r"(?=$|[。！？；，.!?;,])"
CONSTRUCTED_VALUE = (
    r"(?:是|等于)\s*(?:完整(?:的)?\s*)?"
    r"(?:(?:源文件|输入文件|文件|快照)(?:内容|字节)?的\s*)?"
    r"(?:SHA[- ]?\d+|哈希值|摘要)"
)
CONSTRUCTION = (
    r"由\s*[^。！？；，.!?;,]{1,50}?(?:生成|计算|分配|产生|得到|派生)(?:得到|而来)?"
)


def replay_supported(quote):
    clauses = re.split(r"[。！？；，.!?;,]", quote.replace("`", ""))
    has_result = any(REPLAY_RESULT.search(clause) and not NEGATED.search(clause) for clause in clauses)
    has_query = any(CURRENT_QUERY.match(clause.strip()) for clause in clauses)
    return has_result and has_query


def relation_sources(question, found):
    """Return None for general questions or verified excerpts for typed questions."""
    identifier = IDENTIFIER_QUESTION.search(question)
    if identifier:
        name = identifier["name"].rsplit("的", 1)[-1].removeprefix("请问")
        field = rf"{re.escape(name)}\s*{re.escape(identifier['kind'])}"
        origin = re.compile(rf"{CLAUSE_START}{field}\s*(?:{CONSTRUCTED_VALUE}|{CONSTRUCTION})\s*{CLAUSE_END}", re.I)

        def supported(quote):
            return origin.search(quote.replace("`", ""))

    elif all(pattern.search(question) for pattern in (REPLAY_QUESTION, FIRST_RESULT, CURRENT_RESULT)):
        supported = replay_supported
    else:
        return None

    sources = []
    for item in found[:3]:
        options = [quote for quote in quote_options(item["text"]) if supported(quote)]
        if options:
            sources.append({**item, "quoteOptions": options[:1]})
    if len({(item["docKey"], item["version"]) for item in sources}) > 1:
        return []
    return sources

