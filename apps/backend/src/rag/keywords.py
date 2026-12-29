"""Keyword search (BM25) next to the search by meaning.

For "are there glycans in pig" the search by meaning returns general passages on glycans.
Keyword search weighs a word by how rare it is: "pig" is in 27 passages, "glycan" in 2,000, so
the passages about pigs come first. Its results are added as candidates, and the reranker decides
which of all candidates are shown to the model.
"""

import heapq
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable

_WORD = re.compile(r"[^\W_]+")
# Usual BM25 settings: how much repeating a word counts, and how much long passages are held back.
K1 = 1.2
B = 0.75
_COMMON = frozenset(
    "a about an and any are as at be between by can describe did do does explain for from has have how "
    "i in into is it its me my not of on or tell than that the their them then there these they this "
    "those to was we were what when where which who why will with you your".split()
)


def terms(text: str) -> list[str]:
    """The words of a text, in lower case, without common ones and without a plural "s"."""
    return [
        word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word
        for word in _WORD.findall(text.lower())
        if word not in _COMMON
    ]


class KeywordIndex:
    def __init__(self, passages: Iterable[tuple[str, str]] = ()) -> None:
        """``passages``: (id, text) of every passage."""
        self._ids: list[str] = []
        uses: dict[str, list[tuple[int, int]]] = defaultdict(list)
        lengths: list[int] = []
        for row, (passage_id, text) in enumerate(passages):
            counts = Counter(terms(text))
            self._ids.append(passage_id)
            lengths.append(sum(counts.values()))
            for word, count in counts.items():
                uses[word].append((row, count))
        mean = (sum(lengths) / len(lengths) if lengths else 0) or 1
        self._damping = [K1 * (1 - B + B * length / mean) for length in lengths]
        self._uses = dict(uses)

    def search(self, query: str, k: int) -> list[str]:
        """Ids of the ``k`` passages that match the words of ``query`` best, best first."""
        scores: dict[int, float] = defaultdict(float)
        for word in dict.fromkeys(terms(query)):
            uses = self._uses.get(word, ())
            weight = math.log(1 + (len(self._ids) - len(uses) + 0.5) / (len(uses) + 0.5))
            for row, count in uses:
                scores[row] += weight * count * (K1 + 1) / (count + self._damping[row])
        return [self._ids[row] for row in heapq.nsmallest(k, scores, key=lambda row: (-scores[row], row))]
