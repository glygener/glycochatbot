import re

from langchain_core.documents import Document

from rag.chapter_catalog import ChapterCatalog

# Chunk heading added at ingestion time, e.g. "[Chapter 9: N-Glycans]".
_CHUNK_HEADER = re.compile(r"^\[[^\]\n]{1,400}\]\n")


def is_other_book(doc: Document) -> bool:
    """True for a book or paper other than the main textbook (config/chapter_urls.json).

    Its chapter numbers are its own: Chapter 3 there is not Chapter 3 of the textbook.
    """
    return bool(doc.metadata.get("other_book"))


def source_name(doc: Document) -> object:
    """Short name for logs: a textbook chapter number, or another book's title."""
    if is_other_book(doc):
        return doc.metadata.get("book_name")
    return doc.metadata.get("chapter_number")


def source_label(doc: Document, catalog: ChapterCatalog | None = None) -> str:
    """Human-readable chapter label for a retrieved chunk, e.g. "Chapter 9: N-Glycans"."""
    number = doc.metadata.get("chapter_number")
    if is_other_book(doc):
        parts = [str(doc.metadata.get("book_name") or "Untitled document")]
        if number not in (None, ""):
            parts.append(f"Chapter {number}: {doc.metadata.get('chapter_name')}")
        elif doc.metadata.get("chapter_name"):
            parts.append(str(doc.metadata["chapter_name"]))
        return ", ".join(parts)
    chapter = catalog.get(number) if catalog is not None else None
    name = (chapter.name if chapter else None) or doc.metadata.get("chapter_name")
    if number not in (None, "") and name:
        label = f"Chapter {number}: {name}"
        if doc.metadata.get("section") == "study_guide":
            label += " (study questions)"
        section_title = doc.metadata.get("section_title")
        if section_title:
            label += f" > {section_title}"
        return label
    if name:
        return str(name)
    return "Front matter"


def chunk_text(doc: Document) -> str:
    """Chunk content without the ingestion-time chapter heading."""
    return _CHUNK_HEADER.sub("", doc.page_content.strip(), count=1).strip()


def build_context(
    docs: list[Document],
    catalog: ChapterCatalog | None = None,
    follow_up_from: int | None = None,
    parts: list[str] | None = None,
) -> str:
    """Number each chunk and label it with its chapter.

    Chapter links and page indexes are left out on purpose: the model cites by SOURCE
    number and the application attaches verified chapter names and links afterwards.

    Chunks from position ``follow_up_from`` on were found by searching for the ``parts``
    of the question. A heading before them tells the model that they come last because of
    how they were found, not because they matter less (see the system prompt).
    """
    blocks: list[str] = []
    for index, doc in enumerate(docs, start=1):
        if follow_up_from is not None and index == follow_up_from + 1:
            found = f" (found by searching for each part of the question: {'; '.join(parts)})" if parts else ""
            blocks.append(f"FOLLOW-UP SOURCES{found}")
        blocks.append(f"[SOURCE {index} | {source_label(doc, catalog)}]\n{chunk_text(doc)}")
    return "\n\n".join(blocks)
