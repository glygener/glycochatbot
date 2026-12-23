"""Attach chapter metadata (number, name, NCBI link) to textbook documents.

Two corpus shapes are supported:

* **PDF** (one Document per page, from PyPDFLoader). Chapter openers look like
  ``"9\\nN\\nN-Glycans\\n<authors>..."`` or ``"20 Evolution of Glycan Diversity\\n..."``.
  Chapters are detected in order (1, 2, 3, ...), so a chapter title that is merely
  mentioned on a page cannot start a chapter. Table-of-contents pages and the back-of-book
  index are dropped because they match almost every query and carry no answerable text.
  Glossary pages are labelled with the NCBI glossary link and study-guide pages
  (``"CHAPTER 9: N-GLYCANS"``) are labelled with their chapter.
* **Converted .txt** (a single Document). Chapter openers are
  ``"Essentials of Glycobiology, Fourth Edition\\n9\\nN-Glycans"``.
"""

import json
import logging
import re
from functools import lru_cache

from langchain_core.documents import Document
from glyco_chroma.settings import find_project_root

logger = logging.getLogger(__name__)

BOOK_NAME = "Essentials of Glycobiology, Fourth Edition"
BOOK_URL = "https://www.ncbi.nlm.nih.gov/books/NBK579918/"
ONLINE_URL = "https://www.ncbi.nlm.nih.gov/books/n/glyco4/"
MAX_CHAPTER = 60
HEAD_LINES = 8

_STUDY_GUIDE_RE = re.compile(r"^\s*CHAPTER\s+(\d{1,2})\s*:", re.I)


@lru_cache
def _load_catalog() -> dict:
    root = find_project_root()
    path = root / "config" / "chapter_urls.json"
    if not path.exists():
        logger.warning("config/chapter_urls.json not found; chapter links will be generic.")
        return {"book_name": BOOK_NAME, "book_url": BOOK_URL, "chapters": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _catalog_titles(catalog: dict) -> dict[int, str]:
    titles: dict[int, str] = {}
    for number, info in (catalog.get("chapters") or {}).items():
        try:
            titles[int(number)] = info.get("name") or ""
        except ValueError:
            continue
    return titles


def _chapter_metadata(catalog: dict, number: int | None, title: str | None) -> dict:
    book_name = catalog.get("book_name") or BOOK_NAME
    if number is None:
        return {
            "book_name": book_name,
            "chapter_url": catalog.get("book_url") or BOOK_URL,
        }
    info = (catalog.get("chapters") or {}).get(str(number), {})
    return {
        "book_name": book_name,
        "chapter_number": number,
        "chapter_name": info.get("name") or title or f"Chapter {number}",
        "chapter_url": info.get("url") or catalog.get("online_edition") or ONLINE_URL,
    }


def is_main_book(pages: list[Document]) -> bool:
    """True for the textbook described in config/chapter_urls.json, whatever its file name.

    Recognised by its contents: the first catalog chapters open in order.
    """
    titles = {n: _norm(t) for n, t in _catalog_titles(_load_catalog()).items()}
    if len(titles) < 3:
        return False
    expected = 1
    for page in pages:
        text = page.page_content or ""
        if not _is_toc_page(text, titles) and _is_chapter_opener(
            text, expected, titles.get(expected, "")
        ):
            expected += 1
            if expected > 3:
                return True
    return False


def annotate_documents(documents: list[Document]) -> list[Document]:
    """Split the corpus on chapter boundaries and attach NCBI chapter metadata."""
    catalog = _load_catalog()
    if len(documents) > 1:
        annotated = _annotate_pages(documents, catalog)
    else:
        annotated = _annotate_text(documents, catalog)
    report_coverage(annotated)
    return annotated or documents


def report_coverage(documents: list[Document]) -> set[int]:
    """Log which chapters were found so a truncated corpus is caught at ingest time."""
    found = {
        int(doc.metadata["chapter_number"])
        for doc in documents
        if doc.metadata.get("chapter_number") is not None
    }
    missing = [n for n in range(1, MAX_CHAPTER + 1) if n not in found]
    print(f"[ingestion] chapter coverage: {len(found)}/{MAX_CHAPTER}")
    if missing:
        preview = ", ".join(str(n) for n in missing[:20])
        more = "" if len(missing) <= 20 else f" (+{len(missing) - 20} more)"
        message = (
            f"[ingestion] WARNING: {len(missing)} chapters are missing from the corpus: "
            f"{preview}{more}. Questions about them cannot be answered or cited. "
            "Ingest the full PDF instead of a partial text extract."
        )
        logger.warning(message)
        print(message)
    return found


# ---------------------------------------------------------------------------
# PDF (page-per-document) corpus
# ---------------------------------------------------------------------------

def _head(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()][:HEAD_LINES]


def _is_toc_page(text: str, norm_titles: dict[int, str]) -> bool:
    """A page that lists three or more "<n> <chapter title>" lines is a table of contents."""
    lines = {_norm(line) for line in text.splitlines() if line.strip()}
    hits = sum(1 for n, title in norm_titles.items() if title and f"{n}{title}" in lines)
    return hits >= 3


def _is_chapter_opener(text: str, number: int, norm_title: str) -> bool:
    if not norm_title:
        return False
    joined = "".join(_norm(line) for line in _head(text))
    prefix = str(number)
    # Allow a drop-cap letter between the number and the title ("9", "N", "N-Glycans").
    return joined.startswith(prefix) and norm_title in joined[: len(prefix) + 3 + len(norm_title)]


def _first_line(text: str) -> str:
    head = _head(text)
    return _norm(head[0]) if head else ""


def _annotate_pages(documents: list[Document], catalog: dict) -> list[Document]:
    titles = _catalog_titles(catalog)
    norm_titles = {n: _norm(t) for n, t in titles.items()}
    glossary = catalog.get("glossary") or {}

    annotated: list[Document] = []
    current: int | None = None
    section = "front"  # front -> chapters -> glossary -> study -> index

    for document in documents:
        text = document.page_content or ""
        if not text.strip():
            continue

        first = _first_line(text)
        expected = (current or 0) + 1
        if (
            section in ("front", "chapters")
            and expected <= MAX_CHAPTER
            and not _is_toc_page(text, norm_titles)
            and _is_chapter_opener(text, expected, norm_titles.get(expected, ""))
        ):
            current = expected
            section = "chapters"
        elif section == "chapters" and current == MAX_CHAPTER and first.startswith("glossary"):
            section = "glossary"
        if section in ("chapters", "glossary") and first.startswith("studyguide"):
            section = "study"
        if section in ("glossary", "study") and first.startswith("index"):
            section = "index"

        if section == "index":
            continue  # back-of-book index: page-number lists, no answerable text
        if section == "front" and _is_toc_page(text, norm_titles):
            continue  # table of contents: matches every query, never a useful citation

        metadata = dict(document.metadata)
        if section == "chapters":
            metadata.update(_chapter_metadata(catalog, current, titles.get(current or 0)))
            metadata["section"] = "chapter"
        elif section == "glossary":
            metadata["book_name"] = catalog.get("book_name") or BOOK_NAME
            metadata["chapter_name"] = glossary.get("name") or "Glossary"
            metadata["chapter_url"] = glossary.get("url") or catalog.get("book_url") or BOOK_URL
            metadata["section"] = "glossary"
        elif section == "study":
            match = _STUDY_GUIDE_RE.match(text)
            if match and 1 <= int(match.group(1)) <= MAX_CHAPTER:
                study_number = int(match.group(1))
                metadata.update(_chapter_metadata(catalog, study_number, titles.get(study_number)))
            else:
                metadata.update(_chapter_metadata(catalog, None, None))
            metadata["section"] = "study_guide"
        else:
            metadata.update(_chapter_metadata(catalog, None, None))
            metadata["section"] = "front_matter"

        annotated.append(Document(page_content=text, metadata=metadata))

    return annotated


# ---------------------------------------------------------------------------
# Converted .txt corpus (single document)
# ---------------------------------------------------------------------------

def _annotate_text(documents: list[Document], catalog: dict) -> list[Document]:
    titles = _learn_titles(documents)
    for number, name in _catalog_titles(catalog).items():
        titles.setdefault(number, name)

    annotated: list[Document] = []
    current_number: int | None = None
    current_title: str | None = None

    for document in documents:
        for number, title, body in _segments(
            document.page_content, titles, current_number, current_title
        ):
            current_number = number
            current_title = title
            if not body.strip():
                continue
            metadata = dict(document.metadata)
            if number is not None and title:
                metadata.update(_chapter_metadata(catalog, number, title))
                metadata["section"] = "chapter"
            else:
                metadata.update(_chapter_metadata(catalog, None, None))
                metadata["section"] = "front_matter"
            # Prefer chapter citation over fake page labels from txt loader
            if metadata.get("page_label") == "extracted":
                metadata["page_label"] = (
                    f"Chapter {number}" if number is not None else "Front matter"
                )
            annotated.append(Document(page_content=body, metadata=metadata))

    return annotated


def _learn_titles(documents: list[Document]) -> dict[int, str]:
    titles: dict[int, str] = {}
    for document in documents:
        lines = document.page_content.splitlines()
        for index, raw in enumerate(lines):
            number = _chapter_number(raw)
            if number is None:
                continue
            title = _next_text(lines, index + 1)
            if title is None or title.isupper() or len(title) > 140:
                continue
            titles.setdefault(number, title)
    return titles


def _segments(
    text: str,
    titles: dict[int, str],
    current_number: int | None,
    current_title: str | None,
):
    lines = text.splitlines()
    buffer: list[str] = []
    number = current_number
    title = current_title

    def flush():
        body = "\n".join(buffer).strip()
        buffer.clear()
        if body:
            return number, title, body
        return None

    index = 0
    while index < len(lines):
        chapter_number = _chapter_number(lines[index])
        if chapter_number is not None:
            heading = titles.get(chapter_number)
            nxt = _next_text(lines, index + 1)
            previous = _previous_text(lines, index - 1)
            if heading and nxt == heading and previous == BOOK_NAME:
                emitted = flush()
                if emitted is not None:
                    yield emitted
                number = chapter_number
                title = heading
        buffer.append(lines[index])
        index += 1

    emitted = flush()
    if emitted is not None:
        yield emitted


def _chapter_number(raw: str) -> int | None:
    text = raw.strip()
    if not text.isdigit():
        return None
    value = int(text)
    if 1 <= value <= MAX_CHAPTER:
        return value
    return None


def _next_text(lines: list[str], start: int) -> str | None:
    for line in lines[start:]:
        text = line.strip()
        if text:
            return text
    return None


def _previous_text(lines: list[str], start: int) -> str | None:
    for line in reversed(lines[: start + 1]):
        text = line.strip()
        if text:
            return text
    return None
