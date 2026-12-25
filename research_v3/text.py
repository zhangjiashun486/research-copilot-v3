"""Source locations and normalized tokens for versioned text passages."""

from dataclasses import dataclass
from io import BytesIO
import re
import unicodedata


MAX_BYTES = 8 * 1024 * 1024
MAX_TEXT = 750_000
MAX_PASSAGE = 1000
TOKEN = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+", re.IGNORECASE)
HAN = re.compile(r"[\u3400-\u9fff]")
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*$")
STOP = set("""
什么 多少 哪里 怎样 怎么 如何 是否 有没有 哪些 哪个 如何 的是 的有 一共 主要
本次 使用 用了 进行 请问 能否 有几 几项 总共 当前 的数 数据 有多少 尚未
多少个 这是 能够 这个 这里 一条 一个 需要 时候 是否 what which how does the
and for with was were from that who when can are use where did you it is in to of do
""".split())
QUESTION_WORDS = re.compile(r"设为多少|总共有多少|共有多少|有多少|是多少|多少|用了什么|是什么|叫什么|什么|"
                            r"哪种|多久|几(?=[个条项天点秒次])|请问")
SPECIFIC_TARGET = re.compile(r"(?:什么|哪种)(?:型号|品牌|规格)的([^？?，,。]+)")
QUANTITY_WORDS = re.compile(r"多少|多久|几(?:个|条|项|天|点|秒|次)|how (?:many|much|long)", re.I)
NUMERIC = re.compile(r"[0-9]|[一二三四五六七八九十百千两]+\s*(?:个|条|项|天|秒|次|分钟|小时)|每(?:秒|分钟|小时|天)")
UPPER_BOUND = re.compile(r"最多|上限|封顶|不超过|至多|maximum|at most|no more than", re.I)
COUNT_UNIT = re.compile(r"(?:多少|几)\s*(分钟|小时|条|个|项|次|份|行|位|天|秒)")
NUMBER = r"(?:\d+(?:,\d{3})*(?:\.\d+)?|[零一二三四五六七八九十百千万亿两]+)"
SENTENCES = re.compile(r"\n+|(?<=[。！？])|(?<=\.)[ \t]+(?=[A-Z])")
MARKDOWN_ITEMS = re.compile(r"\n(?=[ \t]*(?:[-+*]|[0-9]+[.)])[ \t]+)")
CONTEXT_NUMBERS = re.compile(r"\b(?:v|version\s+)\d+(?:\.\d+)*|\b\d{4}-\d{1,2}-\d{1,2}\b", re.I)
UNSPECIFIED = re.compile(r"unspecified|not specified|未明确|未规定|未记录|待核实", re.I)


class ResearchError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class PassageText:
    heading: str
    location: str
    text: str


def terms(text):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    tokens = []
    for m in TOKEN.finditer(normalized):
        word = m.group()
        if HAN.match(word):
            if len(word) == 1:
                tokens.append(word)
            else:
                tokens.extend(word[i:i + 2] for i in range(len(word) - 1))
        else:
            tokens.append(word)
    return tokens


def query_terms(question):
    observed = list(dict.fromkeys(terms(QUESTION_WORDS.sub(" ", question))))
    filtered = [token for token in observed if token not in STOP and (len(token) > 1 or token.isdigit())]
    return (filtered or observed)[:55]


def focus_terms(question):
    end = re.split(r"[，,。；;]", question.strip(" ？?。."))[-1]
    return set(query_terms(end)[-9:])


def quantity_pattern(question):
    if UPPER_BOUND.search(question):
        unit = COUNT_UNIT.search(question)
        if unit or QUANTITY_WORDS.search(question):
            suffix = rf"\s*{unit[1]}" if unit else ""
            gap = r"[^\d零一二三四五六七八九十百千万亿两,.!?;，。；！？\n]{0,12}"
            return re.compile(rf"(?:{UPPER_BOUND.pattern}){gap}{NUMBER}{suffix}", re.I)
    if "几点" in question:
        return re.compile(r"\b\d{1,2}:\d{2}\b|(?:\d{1,2}|[一二三四五六七八九十两]+)\s*点(?:钟|整|半)")
    unit = re.search(r"(?:多少|几)(天|秒|分钟|小时)", question)
    if unit:
        return re.compile(r"(?:\d+(?:\.\d+)?|[一二三四五六七八九十百千两]+)\s*" + unit[1])
    return NUMERIC if QUANTITY_WORDS.search(question) else None


def quote_options(text):
    """A canonicalized paragraph or complete Markdown list item, including its conditions."""
    return [value.strip() for value in MARKDOWN_ITEMS.split(text) if 8 <= len(value.strip()) <= MAX_PASSAGE]


def supports_quantity(text, focus, pattern):
    for sentence in SENTENCES.split(text):
        if UNSPECIFIED.search(sentence):
            continue
        value = CONTEXT_NUMBERS.sub("", sentence)
        if pattern.search(value) and len(focus.intersection(terms(value))) >= min(2, len(focus)):
            return True
    return False


def _selected_pages(selected):
    """Validate an explicit, ordered page selection before touching a PDF."""
    if selected is None:
        return None
    if (not isinstance(selected, (list, tuple)) or not selected
            or any(type(page) is not int for page in selected)
            or any(a >= b for a, b in zip(selected, selected[1:]))):
        raise ResearchError("选读页码须为不重复、升序的正整数页码列表。", 422)
    if selected[0] < 1:
        raise ResearchError("选读页码须从第 1 页起。", 422)
    return tuple(selected)


def normalized_page_selection(extension, data, *, selected_pages=None):
    """Validate page bounds before reuse; all pages has the same canonical scope."""
    if selected_pages is not None and extension not in {"pdf"}:
        raise ResearchError("选读页码仅适用于 PDF 文档。", 422)
    pages = _selected_pages(selected_pages)
    if extension != "pdf":
        return None
    reader = _pdf_reader(data)
    total = len(reader.pages)
    if pages is not None and pages[-1] > total:
        raise ResearchError(f"选读页码超出 PDF 范围（共 {total} 页）。", 422)
    if pages is not None and len(pages) == total:
        return None
    return pages


def _pdf_reader(data):
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise ResearchError("导入 PDF 需先安装可选依赖 pypdf。", 422) from error
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > 120:
            raise ResearchError("PDF 须未加密且最多 120 页。", 422)
        return reader
    except ResearchError:
        raise
    except Exception as error:
        raise ResearchError("无法读取 PDF 的文字，请检查文件结构。", 422) from error


def _text_pages(extension, data, selected_pages=None):
    if selected_pages is not None and extension not in {"pdf"}:
        raise ResearchError("选读页码仅适用于 PDF 文档。", 422)
    selected_pages = _selected_pages(selected_pages)
    if extension in {"md", "txt"}:
        try:
            val = data.decode("utf-8-sig")
        except UnicodeError as error:
            raise ResearchError("文本文件需要使用 UTF-8 编码。") from error
        return [(None, val)]
    reader = _pdf_reader(data)
    try:
        total = len(reader.pages)
        if selected_pages is not None and selected_pages[-1] > total:
            raise ResearchError(f"选读页码超出 PDF 范围（共 {total} 页）。", 422)
        pages = []
        length = 0
        numbers = selected_pages if selected_pages is not None else range(1, total + 1)
        for number in numbers:
            page = reader.pages[number - 1]
            text = page.extract_text() or ""
            length += len(text)
            if length > MAX_TEXT:
                raise ResearchError("文档抽取后的文字超过上限。", 422)
            pages.append((number, text))
        return pages
    except ResearchError:
        raise
    except Exception as error:
        raise ResearchError("无法读取 PDF 的文字，请检查文件结构。", 422) from error


def extract(extension, data, *, selected_pages=None):
    result = []
    for page, text in _text_pages(extension, data, selected_pages):
        if len(text) > MAX_TEXT:
            raise ResearchError("文档抽取后的文字超过上限。", 422)
        result.extend(_blocks(text, extension == "md", page))
    if not result:
        raise ResearchError("文件没有可索引的文字，扫描 PDF 需先做 OCR。", 422)
    return result


def _blocks(text, markdown, page):
    result = []
    block = []
    heading = ""
    size = 0
    fenced = False

    def emit():
        nonlocal size
        if block:
            start, end = block[0][0], block[-1][0]
            location = f"第 {page} 页" if page is not None else (
                f"第 {start} 行" if start == end else f"第 {start}–{end} 行")
            original = "\n".join(value for _, value in block).strip()
            if original:
                result.append(PassageText(heading, location, original))
            block.clear()
        size = 0

    for idx, line in enumerate(text.splitlines(), 1):
        standard_heading = HEADING.match(line) if markdown and not fenced else None
        if standard_heading:
            emit()
            heading = standard_heading[1].strip().rstrip("#").strip()[:180]
            # Keep the heading itself searchable and citable only with body text.
            continue
        if markdown and line.lstrip().startswith("```"):
            fenced = not fenced
        if not line.strip():
            if not fenced:
                emit()
            elif block:
                block.append((idx, line))
                size += 1
            continue
        if size + len(line) + 1 > MAX_PASSAGE:
            emit()
        for offset in range(0, len(line), MAX_PASSAGE):
            segment = line[offset:offset + MAX_PASSAGE]
            if offset:
                emit()
            block.append((idx, segment))
            size += len(segment) + 1
    emit()
    return result
