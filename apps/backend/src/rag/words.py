"""Find passages by an exact word that search by meaning missed.

The embedding model does not know rare names, such as an enzyme described in a single
paper: "What is quimbolase?" returned no passage from the paper about it. When such a word
is in the index but in none of the passages found, the passages that use it are added as
candidates. The reranker still decides whether they are relevant. Words in the embedding
model's own vocabulary ("made", "protein") are left to the search by meaning.
"""

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence

_WORD = re.compile(r"[^\W_]+")
MIN_LENGTH = 4
MAX_PASSAGES = 200  # a word used in more passages than this is not a rare name


def words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if len(w) >= MIN_LENGTH and not w.isdigit()}


class WordIndex:
    def __init__(
        self, passages: Iterable[tuple[str, str]] = (), known: Collection[str] = frozenset()
    ) -> None:
        """``passages``: (id, text) of every passage; ``known``: words never looked up."""
        self._ids: list[str] = []
        self._known = known
        rows: dict[str, list[int]] = defaultdict(list)
        for row, (passage_id, text) in enumerate(passages):
            self._ids.append(passage_id)
            for word in words(text):
                if word in known:
                    continue
                if len(rows[word]) <= MAX_PASSAGES:
                    rows[word].append(row)
        self._in_books = frozenset(rows)
        self._rows = {w: tuple(r) for w, r in rows.items() if len(r) <= MAX_PASSAGES}

    def unknown(self, text: str) -> list[str]:
        """Words that neither the books nor the embedding model know: maybe misspelled.

        Codes with digits are left out. Without a vocabulary to compare with: none."""
        if not self._known:
            return []
        return sorted(
            w for w in words(text) if w.isalpha() and w not in self._known and w not in self._in_books
        )

    def missing(self, query: str, found: Sequence[str]) -> dict[str, list[str]]:
        """Rare words of ``query`` that no found text contains, with their passage ids."""
        rare = {w for w in words(query) if w in self._rows}
        if rare:
            rare -= words(" ".join(found))
        return {w: [self._ids[row] for row in self._rows[w]] for w in sorted(rare)}


def best_uses(word: str, texts: Sequence[str], limit: int) -> list[int]:
    """Positions of the texts that use ``word`` most, earliest first when equal."""
    counts = [_WORD.findall(text.lower()).count(word) for text in texts]
    return sorted(range(len(texts)), key=lambda i: -counts[i])[:limit]
