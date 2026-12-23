from types import SimpleNamespace

from langchain_core.documents import Document

from rag import words
from rag.retriever import VectorRetriever
from rag.words import WordIndex, best_uses

TEXTS = {"1": "Sialidases remove sialic acid.", "2": "Quimbolase, a new enzyme.",
         "3": "Zinc keeps quimbolase active; quimbolase is stable.", "4": "Study: name quimbolase."}
SECTIONS = {"4": "study_guide"}


def test_only_words_the_search_missed_are_looked_up(monkeypatch):
    index = WordIndex(TEXTS.items())
    assert index.missing("What is quimbolase?", [TEXTS["1"]]) == {"quimbolase": ["2", "3", "4"]}
    assert index.missing("What is quimbolase?", [TEXTS["2"]]) == {}  # already found
    assert index.missing("What is flurbozyme?", [TEXTS["1"]]) == {}  # in no passage
    known = WordIndex(TEXTS.items(), known={"zinc", "stable"})
    assert known.missing("zinc quimbolase", []) == {"quimbolase": ["2", "3", "4"]}
    monkeypatch.setattr(words, "MAX_PASSAGES", 1)
    assert WordIndex(TEXTS.items()).missing("quimbolase zinc", []) == {"zinc": ["3"]}  # too common
    assert best_uses("quimbolase", list(TEXTS.values()), 2) == [2, 1]


class Store:
    def similarity_search(self, query, k, filter=None):
        return [Document(page_content=TEXTS["1"], metadata={})]

    def get(self, ids, include):
        return {"documents": [TEXTS[i] for i in ids], "metadatas": [{"section": SECTIONS.get(i)} for i in ids]}


def test_retriever_adds_passages_with_a_missed_word():
    config = SimpleNamespace(top_k_retrieval=5, top_k_routed=2)
    found = VectorRetriever(Store(), config, "Book", lambda: WordIndex(TEXTS.items())).retrieve("quimbolase")
    assert [d.page_content for d in found] == [TEXTS["1"], TEXTS["3"], TEXTS["2"]]
    broken = VectorRetriever(Store(), config, "Book", lambda: 1 / 0)
    assert len(broken.retrieve("quimbolase")) == 1  # the lookup never breaks a question
