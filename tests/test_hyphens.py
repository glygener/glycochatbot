import pytest

from rag import hyphens
from rag.hyphens import HyphenRestorer, add_hyphens, learn_terms

BOOK = [
    "N-glycan N-glycan N-linked N-linked O-GlcNAc O-GlcNAc CDG-II CDG-II GT-A GT-A GT-A",
    "UDP-N-acetylglucosamine UDP-N-acetylglucosamine P\u2011selectin P-selectin",
    "glycosyltransferase glycosyltransferase glycosyl-transferase glycosyl-transferase",
    "a-series a-series T-cell T-cell T cell T cell N- and O-linked glycans",
    "seen-once glycan glycans 1-20 1-20 14000-15000 14000-15000",
]


@pytest.mark.parametrize("typed, expected", [
    ("the ER Nglycan assembly", "the ER N-glycan assembly"),
    ("nglycan", "n-glycan"),  # the user's own letters are kept
    ("Nlinked, (OGlcNAc)", "N-linked, (O-GlcNAc)"),
    ("CDGII and Pselectin", "CDG-II and P-selectin"),
    ("Nacetylglucosamine", "N-acetylglucosamine"),  # learned from a longer name
    ("UDP-Nacetylglucosamine", "UDP-N-acetylglucosamine"),
    ("UDPNacetylglucosamine", "UDP-N-acetylglucosamine"),
    ("What are n glycans", "What are n glycans"),  # plural not in this small book
    ("the N glycan, N- glycan and N -glycan", "the N-glycan, N-glycan and N-glycan"),
    ("N\nglycan and P selectin", "N-glycan and P-selectin"),
])
def test_lost_hyphens_are_restored(typed, expected):
    assert add_hyphens(typed, learn_terms(BOOK)) == expected


@pytest.mark.parametrize("text", [
    "N-glycan and O-GlcNAc",  # already right
    "glycosyltransferase",  # the book also writes it without a hyphen
    "a series of glycans",  # "a" is a word here, not part of "a-series"
    "a T cell",  # the book also writes it with a space
    "N- and O-GlcNAc",  # shared ending, not a gap
    "GTA",  # too short to be sure
    "seenonce",  # one use may be a line break
    "1400015000",  # numbers
    "glycosilation of GalNAc",  # misspelled or unknown: never touched
])
def test_other_words_are_left_alone(text):
    assert add_hyphens(text, learn_terms(BOOK)) == text


class FakeStore:
    def __init__(self, docs):
        self.docs, self.reads, self._collection = docs, 0, self

    def count(self):
        return len(self.docs)

    def get(self, include, limit, offset):
        self.reads += 1
        page = self.docs[offset:offset + limit]
        return {"ids": [str(offset + i) for i in range(len(page))], "documents": page,
                "metadatas": [None] * len(page)}


def test_a_book_added_later_is_learned_without_a_restart(monkeypatch):
    store = FakeStore(list(BOOK))
    restorer = HyphenRestorer(store)
    assert restorer.restore("Nglycan QTOF") == "N-glycan QTOF"
    store.docs.append("A second book: Q-TOF7 Q-TOF7")
    assert restorer.restore("QTOF7") == "QTOF7"  # the index is not checked every question
    monkeypatch.setattr(hyphens, "CHECK_INTERVAL", -1.0)
    assert restorer.restore("QTOF7 Nglycan") == "Q-TOF7 N-glycan"
    reads = store.reads
    restorer.restore("Nglycan")
    assert store.reads == reads  # unchanged index: not read again


def test_large_indexes_are_read_in_pages(monkeypatch):
    monkeypatch.setattr(hyphens, "PAGE_SIZE", 2)
    assert HyphenRestorer(FakeStore(list(BOOK))).restore("Pselectin CDGII") == "P-selectin CDG-II"


def test_index_errors_never_break_a_question(monkeypatch):
    store = FakeStore(list(BOOK))
    restorer = HyphenRestorer(store)
    monkeypatch.setattr(hyphens, "CHECK_INTERVAL", -1.0)
    monkeypatch.setattr(store, "count", lambda: 1 / 0)
    assert restorer.restore("Nglycan") == "N-glycan"  # keeps the last good list
