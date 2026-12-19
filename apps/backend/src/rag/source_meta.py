import re

from langchain_core.documents import Document

from rag.chapter_catalog import ChapterCatalog
from rag.context_builder import chunk_text
from rag.schemas import RAGResponse, SourceCitation

EXCERPT_CHARS = 180


def build_citations(
    docs: list[Document],
    response: RAGResponse,
    catalog: ChapterCatalog,
    scores: list[float] | None = None,
    related_margin: float | None = None,
    max_related: int | None = None,
) -> list[SourceCitation]:
    """One citation per distinct chapter among the retrieved chunks.

    * Chapters the model cited come first (``cited=True``), in the model's order. The model
      returns source numbers only (writing excerpts doubled its output and added about a
      second per answer); the excerpt is taken from the passage unless the model gives one.
    * Every other chapter among the retrieved chunks follows (``cited=False``), so the
      reader still sees all chapters the answer was drawn from (issue #40 comment).
    * Chapter name and link come from config/chapter_urls.json, never from the model.
    * With ``scores`` (the reranker score of each chunk, aligned with ``docs``), a related
      chapter is kept only if its best chunk scored within ``related_margin`` of the top
      chunk, and at most ``max_related`` are kept. With 12+ passages per answer, listing
      every uncited chapter showed unrelated ones such as Fungi or Archaea (run 2 grading).
    * Refusals get no sources.
    """
    if not response.in_scope or not docs:
        return []

    llm_sources = {s.source_id: s for s in response.sources if 1 <= s.source_id <= len(docs)}
    order = list(dict.fromkeys(llm_sources))  # model's order, deduplicated
    order += [i for i in range(1, len(docs) + 1) if i not in llm_sources]

    seen: set[str] = set()
    citations: list[SourceCitation] = []
    fallback: SourceCitation | None = None
    for source_id in order:
        doc = docs[source_id - 1]
        cited = source_id in llm_sources
        citation = _citation(doc, source_id, cited, llm_sources.get(source_id), catalog)
        key = _chapter_key(citation)
        if key is None:
            fallback = fallback or citation
            continue
        if key in seen:
            # A second chunk from an already-listed chapter; upgrade it to cited if needed.
            if cited:
                for existing in citations:
                    if _chapter_key(existing) == key and not existing.cited:
                        existing.cited = True
            continue
        seen.add(key)
        citations.append(citation)

    if not citations and fallback is not None:
        return [fallback]
    # Cited chapters first, then related ones; stable within each group.
    citations = sorted(citations, key=lambda c: not c.cited)
    if scores is None or len(scores) != len(docs):
        return citations
    return [c for c in citations if c.cited] + _strong_related(
        [c for c in citations if not c.cited], docs, scores, catalog, related_margin, max_related
    )


def _strong_related(
    related: list[SourceCitation],
    docs: list[Document],
    scores: list[float],
    catalog: ChapterCatalog,
    margin: float | None,
    limit: int | None,
) -> list[SourceCitation]:
    """Related chapters whose best chunk scored close to the top chunk, best first."""
    best: dict[str, float] = {}
    for doc, score in zip(docs, scores):
        key = _chapter_key(_citation(doc, 0, False, None, catalog))
        if key is not None and score > best.get(key, float("-inf")):
            best[key] = score
    top = max(scores) if scores else 0.0
    kept = [
        c for c in related
        if margin is None or best.get(_chapter_key(c), float("-inf")) >= top - margin
    ]
    kept.sort(key=lambda c: best.get(_chapter_key(c), float("-inf")), reverse=True)
    return kept if limit is None else kept[:limit]


def _chapter_key(citation: SourceCitation) -> str | None:
    if citation.chapter_number not in (None, ""):
        return f"ch{citation.chapter_number}"
    if citation.chapter_name:
        return citation.chapter_name.lower()
    return None


def _citation(
    doc: Document,
    source_id: int,
    cited: bool,
    llm_source: SourceCitation | None,
    catalog: ChapterCatalog,
) -> SourceCitation:
    meta = doc.metadata
    number = meta.get("chapter_number")
    chapter = catalog.get(number)
    name = chapter.name if chapter else (meta.get("chapter_name") or None)
    url = chapter.url if chapter else (meta.get("chapter_url") or None)
    if number in (None, "") and name and name == catalog.glossary_name:
        url = catalog.glossary_url or url

    excerpt = (llm_source.excerpt if llm_source else "") or _excerpt(doc)
    relevance = (llm_source.relevance if llm_source else "") or (
        "Cited in the answer." if cited else "Related passage retrieved for this question."
    )
    return SourceCitation(
        source_id=source_id,
        page=meta.get("page"),
        page_label=meta.get("page_label"),
        book_name=meta.get("book_name") or catalog.book_name,
        chapter_number=number if number not in ("",) else None,
        chapter_name=name,
        chapter_url=url,
        excerpt=excerpt,
        relevance=relevance,
        cited=cited,
    )


def _excerpt(doc: Document) -> str:
    text = " ".join(chunk_text(doc).split())
    if len(text) > EXCERPT_CHARS:
        text = text[: EXCERPT_CHARS - 3].rstrip() + "..."
    return text



# Inline citations -----------------------------------------------------------------------
#
# The model cites passages inline as [SOURCE 2] or [SOURCE 2, 5]. Those numbers only mean
# something inside the prompt, so they are replaced with the chapter the passage came from,
# e.g. "(Ch. 9)", which matches the chapter list under "Sources".

_NUM_LIST = r"\d+(?:\s*(?:,|;|&|and)\s*(?:SOURCES?\s*)?\d+)*"
# "SOURCE" is optional inside square brackets: the model sometimes writes "[1, 10]" instead
# of "[SOURCE 1, 10]", and those numbers reached the reader unconverted (run 2, Q10).
_BRACKETED = (
    rf"(?:\[\s*(?:SOURCES?\s*)?{_NUM_LIST}\s*(?:\|[^\]]*)?\]"
    rf"|\(\s*SOURCES?\s*{_NUM_LIST}\s*\))"
)
# One or more bracketed markers in a row, e.g. "[SOURCE 1][SOURCE 3]".
_MARKER_RUN = re.compile(rf"\s*{_BRACKETED}(?:\s*{_BRACKETED})*", re.I)
# A marker written as words, e.g. "According to SOURCE 3, ...".
_BARE_MARKER = re.compile(rf"\bSOURCES?\s+({_NUM_LIST})\b", re.I)


def inline_source_ids(answer: str) -> list[int]:
    """SOURCE numbers cited in the answer text, in order of first appearance."""
    ids: list[int] = []
    for match in list(_MARKER_RUN.finditer(answer)) + list(_BARE_MARKER.finditer(answer)):
        for number in re.findall(r"\d+", match.group(0)):
            if int(number) not in ids:
                ids.append(int(number))
    return ids


def _chapter_labels(numbers: list[int], docs: list[Document], catalog: ChapterCatalog) -> list[str]:
    chapters: list[int] = []
    other: list[str] = []
    for number in numbers:
        if not 1 <= number <= len(docs):
            continue  # points outside the context: drop it
        meta = docs[number - 1].metadata
        chapter = meta.get("chapter_number")
        if isinstance(chapter, int) or (isinstance(chapter, str) and chapter.isdigit()):
            if int(chapter) not in chapters:
                chapters.append(int(chapter))
        else:
            name = meta.get("chapter_name") or ""
            label = "Glossary" if name and name == catalog.glossary_name else name
            if label and label not in other:
                other.append(label)
    labels = []
    if chapters:
        labels.append("Ch. " + ", ".join(str(c) for c in chapters))
    return labels + other


def link_inline_citations(answer: str, docs: list[Document], catalog: ChapterCatalog) -> str:
    """Replace [SOURCE n] markers with chapter references such as "(Ch. 9)" or "(Ch. 9, 10)"."""

    def bracketed(match: re.Match) -> str:
        labels = _chapter_labels([int(n) for n in re.findall(r"\d+", match.group(0))], docs, catalog)
        return f" ({'; '.join(labels)})" if labels else ""

    def bare(match: re.Match) -> str:
        labels = _chapter_labels([int(n) for n in re.findall(r"\d+", match.group(1))], docs, catalog)
        if not labels:
            return "the textbook"
        return "; ".join(label.replace("Ch. ", "Chapter ", 1) for label in labels)

    text = _MARKER_RUN.sub(bracketed, answer)
    text = _BARE_MARKER.sub(bare, text)
    text = re.sub(r"(\(Ch\. [\d, ]+\))(\s*\1)+", r"\1", text)  # "(Ch. 9) (Ch. 9)" -> "(Ch. 9)"
    text = re.sub(r"[ \t]+([.,;:!?])", r"\1", text)  # no space before punctuation
    text = re.sub(r"[ \t]{2,}", " ", text)
    # Lines, not paragraphs: each list item keeps its own reference (run 2, Q1 lost them).
    text = "\n".join(_collapse_repeats(line) for line in text.split("\n"))
    return text.strip()


_REF = re.compile(r" \((?:Ch\. [\d, ]+|Glossary)(?:; [^)]*)?\)")


def _collapse_repeats(paragraph: str) -> str:
    """Within a line, keep a reference only at the end of a run of identical ones.

    A reference therefore appears wherever the chapter changes.

    "A (Ch. 36). B (Ch. 36). C (Ch. 9)." -> "A. B (Ch. 36). C (Ch. 9)."
    """
    refs = list(_REF.finditer(paragraph))
    drop = {
        i for i in range(len(refs) - 1) if refs[i].group(0) == refs[i + 1].group(0)
    }
    if not drop:
        return paragraph
    out, last = [], 0
    for i, ref in enumerate(refs):
        if i in drop:
            out.append(paragraph[last:ref.start()])
            last = ref.end()
    out.append(paragraph[last:])
    return "".join(out)
