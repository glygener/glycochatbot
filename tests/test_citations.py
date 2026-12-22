from langchain_core.documents import Document

from api.formatting import format_display_answer
from rag.chapter_catalog import load_catalog
from rag.context_builder import build_context
from rag.schemas import RAGResponse, SourceCitation
from rag.source_meta import build_citations

from conftest import ROOT

catalog = load_catalog(str(ROOT))
GENERIC = "https://www.ncbi.nlm.nih.gov/books/n/glyco4/"


def doc(chapter, text, name=None, url=GENERIC, section="chapter"):
    meta = {"page": 1, "page_label": "2", "section": section, "chapter_url": url}
    if chapter is not None:
        meta.update(chapter_number=chapter, chapter_name=name or f"Chapter {chapter}")
    if name and chapter is None:
        meta["chapter_name"] = name
    return Document(page_content=f"[Chapter {chapter}: x]\n{text}", metadata=meta)


DOCS = [doc(1, "Glycans overview."), doc(9, "N-glycans are attached to Asn."),
        doc(9, "More on N-glycans."), doc(3, "Oligosaccharides."), doc(None, "Preface text.")]


def test_cited_chapters_first_with_catalog_links():
    response = RAGResponse(
        answer="N-glycans...", in_scope=True,
        sources=[SourceCitation(source_id=2, excerpt="attached to Asn", relevance="defines")],
    )
    cites = build_citations(DOCS, response, catalog)
    assert [c.chapter_number for c in cites] == [9, 1, 3]
    assert cites[0].cited and not cites[1].cited and not cites[2].cited
    # Stale generic link stored at ingest time is replaced from the catalog.
    assert cites[0].chapter_url == "https://www.ncbi.nlm.nih.gov/books/NBK579964/"
    assert cites[0].chapter_name == "N-Glycans"
    assert cites[0].excerpt == "attached to Asn"
    assert all(c.chapter_url != GENERIC for c in cites)


def test_refusal_has_no_sources():
    response = RAGResponse(answer="Not in the textbook.", in_scope=False)
    assert build_citations(DOCS, response, catalog) == []


def test_invalid_source_ids_are_ignored():
    response = RAGResponse(answer="x", in_scope=True, sources=[SourceCitation(source_id=99)])
    cites = build_citations(DOCS, response, catalog)
    assert {c.chapter_number for c in cites} == {1, 9, 3}
    assert not any(c.cited for c in cites)


def test_context_labels_chapters_without_urls():
    context = build_context(DOCS[:2], catalog)
    assert "[SOURCE 2 | Chapter 9: N-Glycans]" in context
    assert "http" not in context
    assert "[Chapter 9: x]" not in context  # ingestion header is not repeated


def test_display_groups_sources_and_related_chapters():
    cites = build_citations(
        DOCS,
        RAGResponse(answer="A", in_scope=True, sources=[SourceCitation(source_id=2)]),
        catalog,
    )
    text = format_display_answer("Answer.", cites)
    assert "**Sources:**" in text and "**Related chapters:**" in text
    assert text.index("Chapter 9: N-Glycans") < text.index("**Related chapters:**")
    assert "https://www.ncbi.nlm.nih.gov/books/NBK579964/" in text


def test_refusals_and_session_replies_get_no_footer():
    assert format_display_answer("Nice to meet you.", [], show_book_fallback=False) == (
        "Nice to meet you."
    )
    assert "NBK579918" in format_display_answer("Answer.", [], show_book_fallback=True)


def test_stored_citations_without_cited_flag_still_load():
    old = {"source_id": 1, "excerpt": "e", "relevance": "r", "chapter_number": 1}
    assert SourceCitation.model_validate(old).cited is True


def test_source_numbers_only_get_passage_excerpts():
    # The OpenAI prompt asks for plain source numbers ("sources": [2, 4]) to keep output short.
    import json

    from rag.generator import AnswerGenerator

    data = AnswerGenerator._normalize_payload(
        json.loads('{"answer": "N-glycans [SOURCE 2].", "in_scope": true, "sources": [2, 4]}')
    )
    response = RAGResponse.model_validate(data)
    cites = build_citations(DOCS, response, catalog)
    assert [(c.chapter_number, c.cited) for c in cites][:2] == [(9, True), (3, True)]
    assert cites[0].excerpt == "N-glycans are attached to Asn."
    assert cites[0].relevance == "Cited in the answer."
    prompt = (ROOT / "prompts" / "openai" / "system.txt").read_text()
    assert '"sources": [2, 4]' in prompt and '"excerpt"' not in prompt
