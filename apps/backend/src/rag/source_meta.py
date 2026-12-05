from langchain_core.documents import Document

from rag.schemas import SourceCitation


def chapters_from_documents(docs: list[Document]) -> list[SourceCitation]:
    """Build one citation per distinct chapter found in retrieved chunks."""
    seen: set[tuple[str, str]] = set()
    citations: list[SourceCitation] = []

    for index, doc in enumerate(docs, start=1):
        chapter_number = doc.metadata.get("chapter_number")
        chapter_name = doc.metadata.get("chapter_name") or ""
        if chapter_number is None and not chapter_name:
            continue
        key = (str(chapter_number or ""), chapter_name)
        if key in seen:
            continue
        seen.add(key)

        excerpt = " ".join(doc.page_content.split())
        if len(excerpt) > 180:
            excerpt = excerpt[:177].rstrip() + "..."

        citations.append(
            SourceCitation(
                source_id=index,
                page=doc.metadata.get("page"),
                page_label=doc.metadata.get("page_label"),
                book_name=doc.metadata.get("book_name")
                or "Essentials of Glycobiology, Fourth Edition",
                chapter_number=chapter_number,
                chapter_name=chapter_name or None,
                chapter_url=doc.metadata.get("chapter_url"),
                excerpt=excerpt,
                relevance="Retrieved textbook passage from this chapter.",
            )
        )
    return citations
