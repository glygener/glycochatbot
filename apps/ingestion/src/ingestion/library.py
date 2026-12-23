"""Books and papers other than the main textbook.

The main textbook has a chapter list (config/chapter_urls.json) and is handled in
``chapters.py``. Any other PDF in the corpus folder is handled here, with no setup:

* its name comes from ``books.json`` in the corpus folder if listed there, then from the
  title stored in the PDF, then from the file name;
* a long PDF (a book) gets chapters from its bookmarks, when it has them;
* a short one (a paper) is cited as a whole;
* its contents pages, reference list and back-of-book index are left out when they can be
  recognised.

``books.json`` is optional:

    {"smith2024.pdf": {"title": "Glycan arrays in practice", "url": "https://doi.org/..."}}

A PDF of 60 pages or more counts as a book, a shorter one as a paper ("Book 2" or "Paper 1"
in answers); ``"type": "paper"`` or ``"type": "book"`` overrides that.
"""

import json
import re
from pathlib import Path

from langchain_core.documents import Document

BOOK_PAGES = 60  # shorter documents are cited as a whole, not by chapter
MIN_CHAPTERS = 3
MAX_TITLE = 160

_NUMBERED = re.compile(r"^(?:chapter\s+)?(\d{1,3})\s*[.:\-\u2013\u2014]?\s+(\S.*)$", re.I)
_REFERENCES = re.compile(r"^\W*(?:\d+\.?\s+)?(references|bibliography|literature cited|works cited)\W*$", re.I)
_AFTER_REFERENCES = re.compile(r"^\W*(appendix|appendices|supplementary|supporting information)\b", re.I)
_SKIPPED_CHAPTERS = re.compile(
    r"^(cover|title( page)?|copyright.*|(table of )?contents|index|references|bibliography"
    r"|dedication|contributors|half ?title.*)$",
    re.I,
)
# Titles that PDF writers store when nobody set one.
_USELESS_TITLE = re.compile(
    r"^(untitled.*|microsoft word.*|.*\.(docx?|pdf|indd|tex|dvi|qxd|rtf)|[\W\d_]*|\S{1,40}:?\S*)$", re.I
)


def clean_title(text: object) -> str:
    """One line without the characters that citations and chunk headings use as marks."""
    title = " ".join(re.sub(r"[\[\]*<>|]", " ", str(text or "")).split())
    return title if len(title) <= MAX_TITLE else title[:MAX_TITLE].rsplit(" ", 1)[0]


def load_details(folder: Path) -> dict[str, dict]:
    path = folder / "books.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
        raise ValueError(f'{path} must look like {{"file.pdf": {{"title": "...", "url": "..."}}}}')
    return data


def document_name(path: Path, pdf_title: object, details: dict) -> str:
    chosen = clean_title(details.get("title"))
    if chosen:
        return chosen
    stored = clean_title(pdf_title)
    if stored and not _USELESS_TITLE.match(stored):
        return stored
    return clean_title(re.sub(r"[_\s]+", " ", path.stem)) or path.name


def read_outline(path: Path) -> list[tuple[int, str]]:
    """Top bookmarks as (page index, title); [] when the PDF has none or they are broken."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(str(path))
        levels: list[list[tuple[int, str]]] = [[], []]

        def walk(items, depth):
            for item in items:
                if isinstance(item, list):
                    if depth + 1 < len(levels):
                        walk(item, depth + 1)
                    continue
                page = reader.get_destination_page_number(item)
                if page is not None and page >= 0:
                    levels[depth].append((page, clean_title(item.title)))

        walk(reader.outline, 0)
    except Exception:  # damaged bookmarks: the text is still usable without chapters
        return []
    # Books with parts keep their chapters one level down ("Part I" > "1 Introduction").
    numbered = [sum(bool(_NUMBERED.match(t)) for _, t in level) for level in levels]
    return sorted(levels[1] if numbered[1] > numbered[0] else levels[0])


def annotate_library_document(
    pages: list[Document],
    name: str,
    url: str | None = None,
    outline: list[tuple[int, str]] = (),
    drop_back_matter: bool = True,
    kind: str | None = None,
) -> list[Document]:
    """Label every page with its document (and chapter, for a book with bookmarks)."""
    if kind not in ("book", "paper"):
        kind = "book" if len(pages) >= BOOK_PAGES else "paper"
    chapters = outline if kind == "book" and len(outline) >= MIN_CHAPTERS else []
    out: list[Document] = []
    in_references = False
    for index, page in enumerate(pages):
        text = page.page_content or ""
        number = page.metadata.get("page", index)
        started = [title for start, title in chapters if start <= number]
        title = started[-1] if started else None
        if title and _SKIPPED_CHAPTERS.match(title):
            continue
        if drop_back_matter and not chapters:
            text, in_references = _without_references(text, in_references, index / len(pages))
        if not text.strip():
            continue
        metadata = dict(page.metadata)
        metadata["book_name"] = name
        metadata["doc_type"] = kind
        metadata["other_book"] = True  # its chapter numbers are not the main textbook's
        metadata["section"] = "chapter" if title else "document"
        if url:
            metadata["chapter_url"] = url
        if title:
            match = _NUMBERED.match(title)
            if match:
                metadata["chapter_number"] = int(match.group(1))
                title = match.group(2)
            metadata["chapter_name"] = title
        out.append(Document(page_content=text, metadata=metadata))
    return out


def _without_references(text: str, inside: bool, position: float) -> tuple[str, bool]:
    """Drop a paper's reference list: it matches many questions and answers none."""
    kept = []
    for line in text.splitlines():
        if inside:
            inside = not _AFTER_REFERENCES.match(line)
        elif position >= 0.4 and _REFERENCES.match(line):
            inside = True
        if not inside:
            kept.append(line)
    return "\n".join(kept), inside
