from rag.schemas import SourceCitation


def _source_value(source: SourceCitation | dict, name: str):
    if isinstance(source, dict):
        return source.get(name)
    return getattr(source, name, None)


def format_display_answer(answer: str, sources: list[SourceCitation] | list[dict]) -> str:
    if not sources:
        return (
            f"{answer.strip()}\n\n---\n"
            "**Source:** *Essentials of Glycobiology, Fourth Edition*\n"
            "https://www.ncbi.nlm.nih.gov/books/NBK579918/"
        )

    lines = ["**Sources:**"]
    for source in sources:
        book_name = _source_value(source, "book_name") or (
            "Essentials of Glycobiology, Fourth Edition"
        )
        chapter_number = _source_value(source, "chapter_number")
        chapter_name = _source_value(source, "chapter_name")
        chapter_url = _source_value(source, "chapter_url")

        if chapter_number and chapter_name:
            label = f"*{book_name}*, Chapter {chapter_number}: {chapter_name}"
        elif chapter_name:
            label = f"*{book_name}*, {chapter_name}"
        elif chapter_number:
            label = f"*{book_name}*, Chapter {chapter_number}"
        else:
            page_label = _source_value(source, "page_label")
            page = _source_value(source, "page")
            page_text = page_label or page
            if page_text and str(page_text) not in {"extracted", "0", "?", "None"}:
                label = f"*{book_name}*, {page_text}"
            else:
                label = f"*{book_name}*"

        lines.append(f"- {label}")
        if chapter_url:
            lines.append(f"  {chapter_url}")

    return f"{answer.strip()}\n\n---\n" + "\n".join(lines)


def best_source(sources: list[SourceCitation]) -> list[SourceCitation]:
    """Keep distinct chapters; fall back to the first source if none have chapters."""
    if not sources:
        return []

    seen: set[tuple[str, str]] = set()
    unique: list[SourceCitation] = []
    for source in sources:
        number = str(_source_value(source, "chapter_number") or "")
        name = str(_source_value(source, "chapter_name") or "")
        if not number and not name:
            continue
        key = (number, name)
        if key in seen:
            continue
        seen.add(key)
        unique.append(source)

    return unique or [sources[0]]
