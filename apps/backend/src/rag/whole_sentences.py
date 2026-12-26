"""Give passages that start in the middle of a sentence the beginning of that sentence.

A section is cut into passages by length, so about half of them start mid-sentence. The words
that are cut off can change the meaning: "cardiolipin, and another self-glycan, hyaluronan" had
lost "Early evidence indicates that more such examples exist, as well as ...". The beginning is
taken from the passage before it, which ends with the same text (chunk overlap).
"""

import logging
import re

from langchain_core.documents import Document

logger = logging.getLogger(__name__)

MAX_ADDED = 500  # characters; a longer beginning is left out
MIN_SHARED = 20  # characters both passages must have in common
_LABEL = re.compile(r"^\[[^\]\n]*\]\s*")
_SENTENCE_START = re.compile(r"(?<=[.!?])[\"”’)]*\s+(?=[\"“(]*[A-Z0-9])")
_ABBREVIATION = re.compile(r"(?:\b(?:e\.g|i\.e|cf|vs|al|Fig|Figs|Ch|Dr|St|No|approx|spp?)|\b[A-Z])\.$")


def _split_label(text: str) -> tuple[str, str]:
    label = _LABEL.match(text)
    return (text[: label.end()], text[label.end():]) if label else ("", text)


def missing_start(body: str, before: str) -> str:
    """The beginning of the first sentence of ``body``, from ``before``; "" if there is none."""
    head = body.lstrip()[:MIN_SHARED]
    at = before.rfind(head) if len(head) == MIN_SHARED else -1
    if at <= 0 or not body.lstrip().startswith(before[at:].rstrip()[: len(body)]):
        return ""
    start = -1
    for match in _SENTENCE_START.finditer(before[: at + 1]):
        if not _ABBREVIATION.search(before[: match.start()]):
            start = match.end()
    added = before[start:at] if start >= 0 else ""
    return added if added.strip() and len(added) <= MAX_ADDED else ""


def complete_sentences(docs: list[Document], retriever) -> list[Document]:
    """``docs`` with the first sentence of each completed where it was cut."""
    try:
        shown = {d.metadata.get("chunk_index") for d in docs}
        wanted = {
            d.metadata["chunk_index"] - 1 for d in docs
            if isinstance(d.metadata.get("chunk_index"), int)
        } - shown
        if not wanted:
            return docs
        rows = retriever.vectorstore.get(
            where={"chunk_index": {"$in": sorted(wanted)}}, include=["documents", "metadatas"]
        )
        before = {m["chunk_index"]: t for t, m in zip(rows["documents"], rows["metadatas"])}
        result = []
        for doc in docs:
            label, body = _split_label(doc.page_content)
            index = doc.metadata.get("chunk_index")
            previous = before.get(index - 1) if isinstance(index, int) else None
            added = ""
            if previous:
                other, text = _split_label(previous)
                added = missing_start(body, text) if other == label else ""
            result.append(
                Document(page_content=label + added + body.lstrip(), metadata=doc.metadata)
                if added else doc
            )
        return result
    except Exception:  # an extra must never break the answer
        logger.exception("Could not complete cut sentences")
        return docs
