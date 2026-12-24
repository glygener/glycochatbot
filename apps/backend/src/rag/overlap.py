"""Remove text that two retrieved chunks share, so the model sees each passage once.

Chunks are cut with an overlap (``chunk_overlap``, 200 characters), and the same passage
can also be indexed twice (for example once in the running text and once next to a
figure caption). Retrieval then fills context slots with repeated text.

* ``drop_near_duplicates`` runs on the reranked list: a chunk whose text is mostly
  (``DUPLICATE_SHARE``) contained in a higher-ranked chunk is skipped, so its slot goes to
  the next most relevant chunk instead.
* ``trim_overlaps`` runs on the final list, just before the context is built: any passage
  of at least ``MIN_OVERLAP`` characters that already appears in an earlier (higher-ranked)
  chunk is cut from the later one and replaced with " … ". A chunk left with almost
  nothing new is dropped.

The higher-ranked chunk always keeps its full text; only repeats are removed. What a dropped
chunk says that the better one does not (often the last sentence of a section) is added to
the end of the better one, if both are from the same chapter (``keep_rest``).
"""

from langchain_core.documents import Document

from rag.context_builder import _CHUNK_HEADER, chunk_text

MIN_OVERLAP = 60  # characters; shorter matches are ordinary shared phrases
DUPLICATE_SHARE = 0.6  # a chunk this much contained in a better one is a duplicate
MIN_REMAINING = 120  # characters of new text a trimmed chunk must keep
GAP = " … "
MIN_REST = 30  # characters; shorter leftovers of a dropped chunk are fragments
REST = "rest"  # metadata key: text of dropped chunks to show after this chunk


GRAM = 30  # characters per snippet used to find shared text (shorter than MIN_OVERLAP)


def _grams(text: str) -> set[str]:
    """Every GRAM-character snippet of ``text``.

    Repeated chunk text is an exact copy (chunk overlap, or the same passage indexed
    twice), so shared spans are found by looking snippets up in a set: fast enough to run
    on every answer, unlike a character-by-character diff.
    """
    return {text[i : i + GRAM] for i in range(len(text) - GRAM + 1)}


def _shared_blocks(earlier: set[str], later: str) -> list[tuple[int, int]]:
    """Spans (start, end) of at least MIN_OVERLAP characters in ``later`` that also appear
    in the text whose snippets are ``earlier``."""
    spans, run_start = [], None
    for i in range(len(later) - GRAM + 2):
        hit = i <= len(later) - GRAM and later[i : i + GRAM] in earlier
        if hit and run_start is None:
            run_start = i
        elif not hit and run_start is not None:
            end = i - 1 + GRAM
            if end - run_start >= MIN_OVERLAP:
                spans.append((run_start, end))
            run_start = None
    return spans


def _shared_chars(earlier: set[str], later: str) -> int:
    return sum(end - start for start, end in _shared_blocks(earlier, later))


def _same_chapter(a: Document, b: Document) -> bool:
    keys = ("book_name", "chapter_number", "chapter_name", "section")
    return all(a.metadata.get(key) == b.metadata.get(key) for key in keys)


def _pieces(trimmed: str) -> list[str]:
    parts = (part.strip() for part in trimmed.split(GAP.strip()))
    return [part for part in parts if len(part) >= MIN_REST]


def _add_rest(kept: Document, pieces: list[str]) -> None:
    rest = kept.metadata.get(REST, [])
    new = [piece for piece in pieces if piece not in rest]
    if new:
        kept.metadata[REST] = [*rest, *new]


def keep_rest(kept: Document, dropped: Document) -> None:
    """Note on ``kept`` what only ``dropped`` says; ``trim_overlaps`` adds it to the text."""
    if not _same_chapter(kept, dropped):
        return
    text = chunk_text(dropped)
    trimmed = _cut(text, _shared_blocks(_grams(chunk_text(kept)), text))
    _add_rest(kept, [*_pieces(trimmed), *dropped.metadata.get(REST, [])])


def drop_near_duplicates(
    scored: list[tuple[Document, float]],
) -> list[tuple[Document, float]]:
    """Skip chunks mostly contained in a higher-ranked chunk (``scored`` is best first)."""
    kept: list[tuple[Document, float]] = []
    kept_grams: list[set[str]] = []
    for doc, score in scored:
        text = chunk_text(doc)
        better = next(
            (
                other
                for (other, _), grams in zip(kept, kept_grams)
                if text and _shared_chars(grams, text) >= DUPLICATE_SHARE * len(text)
            ),
            None,
        )
        if better is not None:
            keep_rest(better, doc)
            continue
        kept.append((doc, score))
        kept_grams.append(_grams(text))
    return kept


def _cut(text: str, spans: list[tuple[int, int]]) -> str:
    pieces, position = [], 0
    for start, end in sorted(spans):
        if start < position:  # overlapping spans: skip the part already cut
            start = position
        if start >= end:
            continue
        pieces.append(text[position:start])
        pieces.append(GAP)
        position = end
    pieces.append(text[position:])
    trimmed = "".join(pieces)
    while GAP + GAP in trimmed:
        trimmed = trimmed.replace(GAP + GAP, GAP)
    return trimmed.strip()


def _new_chars(trimmed: str) -> int:
    return len(trimmed.replace(GAP.strip(), "").strip())


def trim_overlaps(docs: list[Document]) -> tuple[list[Document], dict[int, Document]]:
    """Cut text already shown in an earlier chunk; ``docs`` is in context order.

    Returns the new list and a map from id(new doc) to the original doc (for scores and
    any bookkeeping keyed on the originals). Untouched chunks are returned as is.
    """
    result: list[Document] = []
    origin: dict[int, Document] = {}
    shown: set[str] = set()  # snippets of every chunk placed so far
    for doc in docs:
        text = chunk_text(doc)
        spans = _shared_blocks(shown, text)
        if not spans:
            result.append(doc)
            origin[id(doc)] = doc
            shown |= _grams(text)
            continue
        trimmed = _cut(text, spans)
        if _new_chars(trimmed) < MIN_REMAINING:
            # Too little for a source of its own: goes with the chunk it repeats most.
            hosts = [d for d in result if _same_chapter(d, doc)]
            if hosts:
                better = max(
                    hosts, key=lambda d: _shared_chars(_grams(chunk_text(origin[id(d)])), text)
                )
                _add_rest(better, [*_pieces(trimmed), *doc.metadata.get(REST, [])])
            continue
        header = _CHUNK_HEADER.match(doc.page_content.strip())
        content = (header.group(0) if header else "") + trimmed
        new_doc = Document(page_content=content, metadata=dict(doc.metadata))
        result.append(new_doc)
        origin[id(new_doc)] = doc
        shown |= _grams(text)  # compare later chunks against the full original text
    return _with_rests(result, origin)


def _with_rests(
    docs: list[Document], origin: dict[int, Document]
) -> tuple[list[Document], dict[int, Document]]:
    """Add the noted text of dropped chunks, unless some chunk already shows it."""
    shown = set().union(*(_grams(chunk_text(doc)) for doc in docs))
    result: list[Document] = []
    for doc in docs:
        rest: list[str] = []
        for text in doc.metadata.get(REST, []):
            for piece in _pieces(_cut(text, _shared_blocks(shown, text))):
                if not _grams(piece) <= shown:
                    rest.append(piece)
                    shown |= _grams(piece)
        if rest:
            content = GAP.join([doc.page_content.rstrip(), *rest])
            metadata = {key: value for key, value in doc.metadata.items() if key != REST}
            new_doc = Document(page_content=content, metadata=metadata)
            origin[id(new_doc)] = origin[id(doc)]
            doc = new_doc
        result.append(doc)
    return result, origin
