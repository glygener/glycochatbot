from langchain_core.documents import Document

from rag.chapter_catalog import ChapterCatalog
from rag.context_builder import chunk_text
from rag.schemas import RAGResponse, SourceCitation

EXCERPT_CHARS = 180


def build_citations(
    docs: list[Document],
    response: RAGResponse,
    catalog: ChapterCatalog,
) -> list[SourceCitation]:
    """One citation per distinct chapter among the retrieved chunks.

    * Chapters the model cited come first (``cited=True``), in the model's order, using the
      model's verbatim excerpt.
    * Every other chapter among the retrieved chunks follows (``cited=False``), so the
      reader still sees all chapters the answer was drawn from (issue #40 comment).
    * Chapter name and link come from config/chapter_urls.json, never from the model.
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
    return sorted(citations, key=lambda c: not c.cited)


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

