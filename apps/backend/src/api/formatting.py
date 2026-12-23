from rag.schemas import SourceCitation

DEFAULT_BOOK = "Essentials of Glycobiology, Fourth Edition"
BOOK_URL = "https://www.ncbi.nlm.nih.gov/books/NBK579918/"


def _source_value(source: SourceCitation | dict, name: str):
    if isinstance(source, dict):
        return source.get(name)
    return getattr(source, name, None)


def _label(source: SourceCitation | dict) -> str:
    number = _source_value(source, "label")  # "Book 1", as cited in the text
    title = _title(source)
    return f"**{number}:** {title}" if number else title


def _title(source: SourceCitation | dict) -> str:
    book_name = _source_value(source, "book_name") or DEFAULT_BOOK
    chapter_number = _source_value(source, "chapter_number")
    chapter_name = _source_value(source, "chapter_name")
    if chapter_number not in (None, "") and chapter_name:
        return f"*{book_name}*, Chapter {chapter_number}: {chapter_name}"
    if chapter_name:
        return f"*{book_name}*, {chapter_name}"
    if chapter_number not in (None, ""):
        return f"*{book_name}*, Chapter {chapter_number}"
    if book_name != DEFAULT_BOOK:
        return f"*{book_name}*"  # a paper, or a book without chapters, is cited as a whole
    page_text = _source_value(source, "page_label") or _source_value(source, "page")
    if page_text and str(page_text) not in {"extracted", "0", "?", "None", "Front matter"}:
        return f"*{book_name}*, {page_text}"
    return f"*{book_name}*"


def _lines(title: str, sources: list) -> list[str]:
    lines = [f"**{title}:**"]
    for source in sources:
        lines.append(f"- {_label(source)}")
        url = _source_value(source, "chapter_url")
        if url:
            lines.append(f"  {url}")
    return lines


def _book_order(book: str | None, sources: list) -> tuple[bool, int]:
    """Books by number, then papers by number; unnumbered sources keep their order."""
    label = next((_source_value(s, "label") for s in sources if _source_value(s, "book_name") == book), None)
    if not label:
        return (False, 0)
    kind, number = label.split()
    return (kind == "Paper", int(number))


def format_display_answer(
    answer: str,
    sources: list[SourceCitation] | list[dict],
    show_book_fallback: bool = True,
) -> str:
    """Append the source footer shown in the chat UI.

    Cited chapters are listed under "Sources"; other chapters among the retrieved passages
    under "Related chapters". ``show_book_fallback`` adds the book link when a textbook
    answer has no chapter metadata; it is off for refusals and session replies.
    """
    answer = answer.strip()
    if not sources:
        if not show_book_fallback:
            return answer
        return (
            f"{answer}\n\n---\n"
            f"**Source:** *{DEFAULT_BOOK}*\n"
            f"{BOOK_URL}"
        )

    cited = [s for s in sources if _source_value(s, "cited") is not False]
    related = [s for s in sources if _source_value(s, "cited") is False]
    if not cited:  # nothing explicitly cited: show all retrieved chapters as sources
        cited, related = related, []

    # Chapters of one book stay together, in the order of the numbers in the text.
    order = list(dict.fromkeys(_source_value(s, "book_name") for s in cited))
    order.sort(key=lambda b: _book_order(b, cited))
    cited = sorted(cited, key=lambda s: order.index(_source_value(s, "book_name")))

    lines = _lines("Sources", cited)
    if related:
        lines.append("")
        others = any((_source_value(s, "book_name") or DEFAULT_BOOK) != DEFAULT_BOOK for s in related)
        lines.extend(_lines("Related sources" if others else "Related chapters", related))
    return f"{answer}\n\n---\n" + "\n".join(lines)


def best_source(sources: list[SourceCitation]) -> list[SourceCitation]:
    """Keep distinct chapters; fall back to the first source if none have chapters."""
    if not sources:
        return []

    seen: set[tuple[str, str, str]] = set()
    unique: list[SourceCitation] = []
    for source in sources:
        number = str(_source_value(source, "chapter_number") or "")
        name = str(_source_value(source, "chapter_name") or "")
        book = str(_source_value(source, "book_name") or DEFAULT_BOOK)
        if not number and not name and book == DEFAULT_BOOK:
            continue
        key = (book, number, name)
        if key in seen:
            continue
        seen.add(key)
        unique.append(source)

    return unique or [sources[0]]
