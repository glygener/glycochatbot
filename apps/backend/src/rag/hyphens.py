"""Put back hyphens that are missing from a question ("Nglycan", "N glycan", "N- glycan").

"ER N-glycan assembly" is often pasted from a PDF as "ER Nglycan assembly", and people type
"N glycan". Search treats "Nglycan" as an unknown word and can miss the passage that
answers the question.

The correct forms are not a hand-written list: they are learned from the text in the search
index, so they cover every book in it. The list is built at startup and rebuilt when the
number of indexed passages changes. Only hyphens are added; no letter is ever changed, so a
misspelled or unknown word is left exactly as the user typed it.
"""

import logging
import re
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable
from typing import NamedTuple

from rag.keywords import KeywordIndex
from rag.words import WordIndex

logger = logging.getLogger(__name__)

_WORD = re.compile(r"[^\W_]+")
_TERM = re.compile(r"[^\W_]+(?:[-\u2010\u2011][^\W_]+)*")
_HYPHEN = re.compile(r"[-\u2010\u2011]")
# A single letter, a gap and a word: "N glycan", "N- glycan", "N -glycan".
_GAP = re.compile(r"(?<![^\W_])(?<!['\u2019])([^\W\d_])(\s+[-\u2010\u2011]?\s*|[-\u2010\u2011]\s+)([^\W_]+)")
_LETTER_WORDS = {"a", "i"}  # words of their own: "a series of" is not "a-series of"

MIN_LENGTH = 5  # shorter joined forms are ambiguous: "GTA" is an enzyme, "GT-A" a fold
MIN_COUNT = 2  # a form seen once may be a word split at the end of a line
MIN_RATIO = 10  # the hyphenated form must be this much more common than the joined one
CHECK_INTERVAL = 60.0  # seconds between checks for a changed index
PAGE_SIZE = 5000


class Terms(NamedTuple):
    joined: dict[str, tuple[int, ...]]  # joined form -> hyphen positions: "nglycan" -> (1,)
    spaced: frozenset[str]  # joined forms that also get a hyphen for a space ("n glycan")


NO_TERMS = Terms({}, frozenset())


def learn_terms(texts: Iterable[str]) -> Terms:
    joined: Counter[str] = Counter()
    spaced: Counter[str] = Counter()
    hyphenated: dict[str, Counter[tuple[str, ...]]] = defaultdict(Counter)
    for text in texts:
        for match in _GAP.finditer(text):
            if match.group(2).isspace():
                spaced[(match.group(1) + match.group(3)).lower()] += 1
        for term in _TERM.findall(text):
            parts = tuple(_HYPHEN.split(term.lower()))
            if len(parts) == 1:
                joined[parts[0]] += 1
                continue
            # Neighbouring parts count too: "UDP-N-acetylglucosamine" is also evidence
            # for "N-acetylglucosamine".
            for form in {parts, *zip(parts, parts[1:])}:
                hyphenated["".join(form)][form] += 1

    terms: dict[str, tuple[int, ...]] = {}
    with_space: set[str] = set()
    for key, forms in hyphenated.items():
        form, count = forms.most_common(1)[0]
        if len(key) < MIN_LENGTH or key.isdigit() or count < MIN_COUNT:
            continue
        if count < MIN_RATIO * joined[key]:
            continue  # the books also write it without a hyphen
        positions, end = [], 0
        for part in form[:-1]:
            end += len(part)
            positions.append(end)
        terms[key] = tuple(positions)
        if positions == [1] and key[0].isalpha() and key[0] not in _LETTER_WORDS and count >= MIN_RATIO * spaced[key]:
            with_space.add(key)
    return Terms(terms, frozenset(with_space))


def add_hyphens(text: str, terms: Terms) -> str:
    def close_gap(match: re.Match[str]) -> str:
        letter, _, word = match.groups()
        return f"{letter}-{word}" if (letter + word).lower() in terms.spaced else match.group()

    def fix(match: re.Match[str]) -> str:
        word = match.group()
        positions = terms.joined.get(word.lower())
        if not positions:
            return word
        cuts = (0, *positions, len(word))
        return "-".join(word[a:b] for a, b in zip(cuts, cuts[1:]))

    return _WORD.sub(fix, _GAP.sub(close_gap, text))


class HyphenRestorer:
    """Restores hyphens using the terms in the search index.

    The same reading of the index also fills ``words``, used to look up rare names, and
    ``keywords``, for the keyword search.
    """

    def __init__(self, vectorstore, known_words: Collection[str] = frozenset()) -> None:
        self._known_words = known_words
        self._vectorstore = vectorstore
        self._lock = threading.Lock()
        self._terms = NO_TERMS
        self.words = WordIndex()
        self.keywords = KeywordIndex()
        self._count = -1
        self._checked = 0.0
        self._refresh()

    def restore(self, text: str) -> str:
        if time.monotonic() - self._checked > CHECK_INTERVAL:
            self._refresh()
        fixed = add_hyphens(text, self._terms)
        if fixed != text:
            logger.info("hyphens restored: %r -> %r", text, fixed)
        return fixed

    def _refresh(self) -> None:
        if not self._lock.acquire(blocking=False):
            return  # another request is already checking
        try:
            self._checked = time.monotonic()
            count = self._vectorstore._collection.count()
            if count == self._count:
                return
            passages = list(self._passages())
            self._terms = learn_terms(text for _, text, _ in passages)
            self.words = WordIndex(((i, text) for i, text, _ in passages), self._known_words)
            # Study questions repeat the words of a question without answering it.
            self.keywords = KeywordIndex(
                (i, text) for i, text, section in passages if section != "study_guide"
            )
            self._count = count
            logger.info("learned %s hyphenated terms from %s passages", len(self._terms.joined), count)
        except Exception:  # a helper for search must never break the answer
            logger.exception("Could not read hyphenated terms from the search index")
        finally:
            self._lock.release()

    def _passages(self) -> Iterable[tuple[str, str, str | None]]:
        """Id, text and section of every passage."""
        offset = 0
        while True:
            page = self._vectorstore.get(
                include=["documents", "metadatas"], limit=PAGE_SIZE, offset=offset
            )
            for passage_id, text, meta in zip(page["ids"], page["documents"], page["metadatas"]):
                yield passage_id, text, (meta or {}).get("section")
            if len(page["documents"]) < PAGE_SIZE:
                return
            offset += PAGE_SIZE
