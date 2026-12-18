"""Runtime view of config/chapter_urls.json.

Used for two things:

1. **Citations**: chapter name and NCBI link are resolved from the catalog at answer time,
   so a fix to the catalog takes effect without re-ingesting (older indexes stored the
   generic ``/books/n/glyco4/`` link for chapters 2-60).
2. **Query routing**: a question that names a chapter topic ("what are N-glycans?",
   "what are O-glycans?", "what are fungi?") is mapped to that chapter, so retrieval
   always includes passages from it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

BOOK_NAME = "Essentials of Glycobiology, Fourth Edition"
BOOK_URL = "https://www.ncbi.nlm.nih.gov/books/NBK579918/"
GENERIC_URLS = {
    "https://www.ncbi.nlm.nih.gov/books/n/glyco4/",
    "https://www.ncbi.nlm.nih.gov/books/NBK579918/",
}

# Words that carry no topical signal when matching a chapter title against a question.
_STOPWORDS = {
    "a", "an", "and", "the", "of", "in", "to", "for", "as", "that", "other", "different",
    "common", "view", "new", "future", "directions", "principles", "discovery",
    "classification", "structures", "structural", "biology", "glycans", "glycan",
}


@dataclass(frozen=True)
class Chapter:
    number: int
    name: str
    url: str
    aliases: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ChapterCatalog:
    book_name: str
    book_url: str
    chapters: dict[int, Chapter]
    glossary_name: str | None = None
    glossary_url: str | None = None

    @classmethod
    def from_file(cls, path: Path) -> "ChapterCatalog":
        if not path.exists():
            return cls(book_name=BOOK_NAME, book_url=BOOK_URL, chapters={})
        data = json.loads(path.read_text(encoding="utf-8"))
        chapters: dict[int, Chapter] = {}
        for key, info in (data.get("chapters") or {}).items():
            try:
                number = int(key)
            except ValueError:
                continue
            chapters[number] = Chapter(
                number=number,
                name=str(info.get("name") or f"Chapter {number}"),
                url=str(info.get("url") or data.get("online_edition") or BOOK_URL),
                aliases=tuple(str(a).lower() for a in info.get("aliases") or ()),
            )
        glossary = data.get("glossary") or {}
        return cls(
            book_name=str(data.get("book_name") or BOOK_NAME),
            book_url=str(data.get("book_url") or BOOK_URL),
            chapters=chapters,
            glossary_name=glossary.get("name"),
            glossary_url=glossary.get("url"),
        )

    def get(self, number: object) -> Chapter | None:
        try:
            return self.chapters.get(int(number))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None

    def match_query(self, query: str, limit: int = 2) -> list[int]:
        """Return chapter numbers whose title or aliases appear in the question.

        Matching is whole-word and case-insensitive. Longer matches win, so
        "C-type lectins" routes to Chapter 34 rather than the general lectin chapter.
        """
        text = _normalize(query)
        if not text:
            return []
        scored: list[tuple[int, int]] = []
        for chapter in self.chapters.values():
            best = 0
            for phrase in _match_phrases(chapter):
                if _contains_phrase(text, phrase):
                    best = max(best, len(phrase))
            if best:
                scored.append((best, chapter.number))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [number for _, number in scored[:limit]]


def _normalize(text: str) -> str:
    text = text.lower().replace("‐", "-").replace("–", "-")
    text = re.sub(r"[^a-z0-9\- ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _contains_phrase(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9-]){re.escape(phrase)}(?![a-z0-9-])", text) is not None


@lru_cache(maxsize=None)
def _match_phrases_cached(name: str, aliases: tuple[str, ...]) -> tuple[str, ...]:
    phrases = {_normalize(alias) for alias in aliases if alias}
    title = _normalize(name)
    if title:
        phrases.add(title)
        # Single distinctive title words also count ("Fungi", "Archaea", "Galectins").
        words = [w for w in title.split() if w not in _STOPWORDS and len(w) > 3]
        if len(words) == 1:
            phrases.add(words[0])
    return tuple(sorted(p for p in phrases if p))


def _match_phrases(chapter: Chapter) -> tuple[str, ...]:
    return _match_phrases_cached(chapter.name, chapter.aliases)


@lru_cache
def load_catalog(project_root: str) -> ChapterCatalog:
    return ChapterCatalog.from_file(Path(project_root) / "config" / "chapter_urls.json")
