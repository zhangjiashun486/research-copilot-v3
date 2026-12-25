"""Bounded map-reduce reading for documents that exceed the single-call window.

Each map call sees only one excerpt and must ground every intermediate note in
that excerpt.  The reduce call sees those notes, never uncited model memory,
and its note references are expanded back to original passage citations.
"""

from .generation import GenerationValidationError, resolve_notes, validate_notes
from .text import ResearchError


LONG_MAX_PASSAGES = 1500
LONG_MAX_CHARS = 360_000
CHUNK_CHARS = 20_000
CHUNK_PASSAGES = 120
MAX_CHUNKS = 20


def chunk_passages(sources, *, max_chars=CHUNK_CHARS, max_passages=CHUNK_PASSAGES,
                   max_chunks=MAX_CHUNKS):
    chunks, current, size = [], [], 0

    def emit():
        nonlocal current, size
        if current:
            chunks.append(current)
            current, size = [], 0

    for source in sources:
        cost = len(source["text"]) + len(source["heading"])
        if current and (len(current) >= max_passages or size + cost > max_chars):
            emit()
        current.append(source)
        size += cost
    emit()
    if len(chunks) > max_chunks:
        raise ResearchError(f"长文拆分后超过 {max_chunks} 个分块，请拆分文档后再生成。", 413)
    return chunks


def generate_long(generator, mode, question, sources, history=()):
    chunks = chunk_passages(sources)
    map_chunk = getattr(generator, "map_chunk", None)
    reduce_notes = getattr(generator, "reduce_notes", None)
    if not callable(map_chunk) or not callable(reduce_notes):
        raise ResearchError("当前生成器不支持长文分块，请缩短文章或更换生成器。", 422)
    notes = []
    empty_chunks = 0
    for index, chunk in enumerate(chunks, 1):
        draft = map_chunk(mode, question, chunk, history=history)
        try:
            checked = validate_notes(draft, chunk)
        except ValueError as error:
            raise GenerationValidationError(
                f"第 {index}/{len(chunks)} 个分块的笔记未通过核验：{error}",
                getattr(error, "kind", "protocol")) from None
        if checked["decision"] == "none":
            empty_chunks += 1
        for note in checked["notes"]:
            notes.append({"key": f"N{len(notes) + 1}", **note})
    metadata = {"strategy": "chunked_map_reduce", "sourcePassages": len(sources),
                "chunks": len(chunks), "mapCalls": len(chunks), "emptyChunks": empty_chunks,
                "noteCount": len(notes), "reduceCalls": 0}
    if not notes:
        return {"decision": "abstain", "reason": "insufficient_evidence", "claims": [],
                "abstainSource": "no_extracted_notes"}, metadata
    draft = reduce_notes(mode, question, notes, history=history)
    metadata["reduceCalls"] = 1
    try:
        result = resolve_notes(draft, notes, mode)
    except ValueError as error:
        raise GenerationValidationError(
            f"长文综合的最终核验未通过：{error}", getattr(error, "kind", "protocol")) from None
    result["abstainSource"] = "model"
    return result, metadata
