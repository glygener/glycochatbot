"""Passages that start mid-sentence get the beginning of that sentence (rag/whole_sentences.py)."""

import sys
from pathlib import Path

from langchain_core.documents import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "packages"), str(ROOT / "apps" / "backend" / "src")]

from rag.whole_sentences import complete_sentences, missing_start  # noqa: E402

LABEL = "[Chapter 35: I-Type Lectins > LIGANDS]\n"
FIRST = "Pathogens bind siglecs. Early evidence indicates that other ligands exist, such as cardiolipin, and another self-glycan, hyaluronan."
SECOND = "cardiolipin, and another self-glycan, hyaluronan. Siglecs have many other functions."


def doc(text, index, label=LABEL):
    return Document(page_content=label + text, metadata={"chunk_index": index})


class Store:
    def __init__(self, *docs):
        self.docs = docs
        self.vectorstore = self  # stands in for the retriever and its store

    def get(self, where, include):
        found = [d for d in self.docs if d.metadata["chunk_index"] in where["chunk_index"]["$in"]]
        return {"documents": [d.page_content for d in found], "metadatas": [d.metadata for d in found]}


def test_the_start_of_a_cut_sentence_is_added():
    cut = doc(SECOND, 2)
    [result] = complete_sentences([cut], Store(doc(FIRST, 1)))
    assert result.page_content.startswith(LABEL + "Early evidence indicates that other ligands exist, such as cardiolipin")
    assert "Pathogens" not in result.page_content
    assert cut.page_content == LABEL + SECOND  # the stored passage is not changed
    assert result.metadata == cut.metadata


def test_nothing_is_added_from_another_section_or_a_passage_already_shown():
    cut = doc(SECOND, 2)
    assert complete_sentences([cut], Store(doc(FIRST, 1, "[Chapter 36: Galectins]\n"))) == [cut]
    store = Store(doc(FIRST, 1))
    assert complete_sentences([doc(FIRST, 1), cut], store)[1] is cut


def test_whole_first_sentences_and_unrelated_text_stay():
    assert missing_start("Siglecs have many other functions in cells.", "Some text. Siglecs have many other functions in cells.") == ""
    assert missing_start("nothing of this is in the other passage.", FIRST) == ""


def test_an_abbreviation_does_not_end_a_sentence():
    before = "It is early work (e.g. Smith). It was shown by Smith et al. That binding to cardiolipin is weak and rare."
    assert missing_start("binding to cardiolipin is weak and rare.", before) == "It was shown by Smith et al. That "


def test_a_failed_lookup_keeps_the_passages():
    class Broken:
        vectorstore = property(lambda self: self)

        def get(self, **_):
            raise RuntimeError("no database")

    docs = [doc(SECOND, 2)]
    assert complete_sentences(docs, Broken()) == docs
