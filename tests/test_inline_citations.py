from langchain_core.documents import Document

from rag.chapter_catalog import load_catalog
from rag.pipeline import RAGPipeline
from rag.schemas import RAGResponse, SourceCitation
from rag.source_meta import build_citations, inline_source_ids, link_inline_citations
from session.helpers import build_conversation_history
from session.store import MessageRecord

from conftest import ROOT

CATALOG = load_catalog(ROOT)


def doc(chapter, name="x"):
    return Document(page_content="text", metadata={"chapter_number": chapter, "chapter_name": name})


DOCS = [doc(9), doc(10), doc(9), doc(None, CATALOG.glossary_name), doc(47)]


def test_markers_become_chapter_references():
    answer = "N-glycans attach to Asn [SOURCE 1]. O-glycans attach to Ser [SOURCE 2]."
    assert link_inline_citations(answer, DOCS, CATALOG) == (
        "N-glycans attach to Asn (Ch. 9). O-glycans attach to Ser (Ch. 10)."
    )


def test_multiple_and_same_chapter_sources_are_merged():
    assert link_inline_citations("Both [SOURCE 1, 2].", DOCS, CATALOG) == "Both (Ch. 9, 10)."
    assert link_inline_citations("Twice [SOURCE 1][SOURCE 3].", DOCS, CATALOG) == "Twice (Ch. 9)."
    assert link_inline_citations("Two [SOURCE 1] [SOURCE 5].", DOCS, CATALOG) == "Two (Ch. 9, 47)."
    assert link_inline_citations("Term [SOURCE 4].", DOCS, CATALOG) == "Term (Glossary)."
    assert link_inline_citations("Mixed [SOURCE 2, 4].", DOCS, CATALOG) == "Mixed (Ch. 10; Glossary)."


def test_other_marker_styles():
    assert link_inline_citations("A (SOURCE 2).", DOCS, CATALOG) == "A (Ch. 10)."
    assert link_inline_citations("B [Source 2 | Chapter 10: O-GalNAc].", DOCS, CATALOG) == "B (Ch. 10)."
    assert link_inline_citations("According to SOURCE 5, cancer.", DOCS, CATALOG) == (
        "According to Chapter 47, cancer."
    )
    assert link_inline_citations("Bad [SOURCE 9].", DOCS, CATALOG) == "Bad."
    assert link_inline_citations("No markers here.", DOCS, CATALOG) == "No markers here."


def test_inline_ids_and_paragraphs_kept():
    answer = "One [SOURCE 2].\n\nTwo [SOURCE 1, 2] and SOURCE 5."
    assert inline_source_ids(answer) == [2, 1, 5]
    assert link_inline_citations(answer, DOCS, CATALOG) == "One (Ch. 10).\n\nTwo (Ch. 9, 10) and Chapter 47."


def test_repeated_reference_kept_once_per_run_in_a_paragraph():
    answer = "A [SOURCE 1]. B [SOURCE 3]. C [SOURCE 2]. D [SOURCE 1].\n\nE [SOURCE 1]."
    assert link_inline_citations(answer, DOCS, CATALOG) == (
        "A. B (Ch. 9). C (Ch. 10). D (Ch. 9).\n\nE (Ch. 9)."
    )


def test_inline_citation_lands_under_sources_not_related():
    response = RAGResponse(
        answer="A [SOURCE 1]. B [SOURCE 5].",
        in_scope=True,
        sources=[SourceCitation(source_id=1, excerpt="e")],
    )
    response = RAGPipeline._with_inline_sources(response)
    citations = build_citations(DOCS, response, CATALOG)
    cited = {c.chapter_number for c in citations if c.cited}
    assert cited == {9, 47}


def test_history_drops_chapter_references():
    messages = [
        MessageRecord(id="1", session_id="s", role="user", content="q",
                      citations_json=None, created_at="t"),
        MessageRecord(id="2", session_id="s", role="assistant",
                      content="N-glycans attach to Asn (Ch. 9). Terms (Ch. 9, 10; Glossary).\n---\nSources",
                      citations_json=None, created_at="t"),
    ]
    assert build_conversation_history(messages) == [("q", "N-glycans attach to Asn. Terms.")]


def test_bare_number_markers_become_chapter_references():
    # Run 2, Q10: the model wrote "[1, 10]" instead of "[SOURCE 1, 10]" and the raw
    # passage numbers reached the reader.
    answer = "O-GlcNAc is intracellular [1, 2]. It is a single sugar [5]. Out of range [9]."
    assert inline_source_ids(answer) == [1, 2, 5, 9]
    assert link_inline_citations(answer, DOCS, CATALOG) == (
        "O-GlcNAc is intracellular (Ch. 9, 10). It is a single sugar (Ch. 47). Out of range."
    )


def test_bare_markers_are_listed_under_sources():
    response = RAGResponse(answer="A [2]. B [SOURCE 5].", in_scope=True, sources=[])
    response = RAGPipeline._with_inline_sources(response)
    citations = build_citations(DOCS, response, CATALOG)
    assert {c.chapter_number for c in citations if c.cited} == {10, 47}


def test_non_citation_brackets_are_left_alone():
    text = "Neu5Ac(α2-3)Gal [α2-3] and [Ser/Thr] stay (Ch. 9)."
    assert link_inline_citations(text, DOCS, CATALOG) == text


def test_related_chapters_filtered_by_score_and_capped():
    docs = [doc(9), doc(10), doc(47), doc(23), doc(22), doc(4), doc(5)]
    scores = [6.0, 5.5, 3.0, -2.0, -7.0, 4.0, 2.5]
    response = RAGResponse(
        answer="A [SOURCE 1].", in_scope=True, sources=[SourceCitation(source_id=1)]
    )
    citations = build_citations(
        docs, response, CATALOG, scores=scores, related_margin=4.0, max_related=3
    )
    assert [c.chapter_number for c in citations if c.cited] == [9]
    # 23 (-2.0) and 22 (-7.0) are more than 4.0 below the top (6.0); best first, at most 3.
    assert [c.chapter_number for c in citations if not c.cited] == [10, 4, 47]


def test_related_chapters_unfiltered_without_scores():
    response = RAGResponse(answer="A.", in_scope=True, sources=[SourceCitation(source_id=1)])
    assert len(build_citations(DOCS, response, CATALOG)) == 4


def test_list_items_keep_their_own_references():
    answer = "The sugars are:\n1. Xyl [SOURCE 1].\n2. Fuc [SOURCE 3].\n3. GlcA [SOURCE 2]."
    assert link_inline_citations(answer, DOCS, CATALOG) == (
        "The sugars are:\n1. Xyl (Ch. 9).\n2. Fuc (Ch. 9).\n3. GlcA (Ch. 10)."
    )
