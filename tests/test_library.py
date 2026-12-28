"""Several books and papers in one corpus folder."""

import json

import pytest
from langchain_core.documents import Document

from api.formatting import best_source, format_display_answer
from ingestion import chapters
from ingestion import pipeline as ingest
from ingestion.config import DEFAULT_PDF_NAME, IngestionConfig, corpus_files, resolve_corpus_path
from ingestion.library import annotate_library_document, document_name, load_details
from rag.chapter_catalog import load_catalog
from rag.context_builder import build_context
from rag.reranker import _chapter, _diversify
from rag.schemas import RAGResponse, SourceCitation
from rag.source_meta import build_citations, link_inline_citations, number_sources
from session.helpers import build_conversation_history

from conftest import ROOT

CATALOG = load_catalog(str(ROOT))
MAIN = {"book_name": CATALOG.book_name, "chapter_number": 3, "chapter_name": "Oligosaccharides"}
BOOK = {"book_name": "Array Methods: A Guide", "other_book": True, "chapter_number": 3, "chapter_name": "Printing", "doc_type": "book"}
PAPER = {"book_name": "Squid enzymes", "other_book": True, "doc_type": "paper", "chapter_url": "https://example.org/p"}
DOCS = [Document(page_content=t, metadata=m) for t, m in (("main", MAIN), ("book", BOOK), ("paper", PAPER))]


@pytest.fixture(autouse=True)
def catalog(monkeypatch):
    monkeypatch.setattr(chapters, "find_project_root", lambda *a, **k: ROOT)
    chapters._load_catalog.cache_clear()


def pages(*texts, **meta):
    return [Document(page_content=t, metadata={"page": i, **meta}) for i, t in enumerate(texts)]


# Ingestion ---------------------------------------------------------------------------------


def test_corpus_path_is_a_file_or_a_folder(tmp_path, monkeypatch):
    (tmp_path / "corpus" / "papers").mkdir(parents=True)
    for name in ("b.pdf", "papers/a.PDF", "notes.docx", ".hidden.pdf"):
        (tmp_path / "corpus" / name).write_text("x")
    monkeypatch.delenv("PDF_PATH", raising=False)
    monkeypatch.setenv("CORPUS_PATH", "corpus")  # relative to the project root
    folder = resolve_corpus_path(tmp_path, tmp_path / "data")
    assert [f.name for f in corpus_files(folder)] == ["b.pdf", "a.PDF"]
    monkeypatch.setenv("CORPUS_PATH", str(folder / "b.pdf"))
    assert corpus_files(resolve_corpus_path(tmp_path, tmp_path)) == [folder / "b.pdf"]
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("CORPUS_PATH", "empty")
    with pytest.raises(FileNotFoundError, match="no PDFs"):
        resolve_corpus_path(tmp_path, tmp_path)


def test_corpus_folder_is_the_default(tmp_path, monkeypatch):
    monkeypatch.delenv("PDF_PATH", raising=False)
    monkeypatch.delenv("CORPUS_PATH", raising=False)
    monkeypatch.setenv("CORPUS_FILE", "old.pdf")  # left over in an .env file: ignored
    (tmp_path / DEFAULT_PDF_NAME).write_text("x")
    assert resolve_corpus_path(tmp_path, tmp_path) == tmp_path / DEFAULT_PDF_NAME
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "a.pdf").write_text("x")
    assert resolve_corpus_path(tmp_path, tmp_path) == tmp_path / "corpus"


def test_shipped_books_json_is_valid():
    assert load_details(ROOT / "corpus")


def test_document_names(tmp_path):
    file = tmp_path / "smith_2024.pdf"
    assert document_name(file, "Stored title of a paper", {"title": "Chosen [title]"}) == "Chosen title"
    assert document_name(file, "Stored title of a paper", {}) == "Stored title of a paper"
    for useless in (None, "untitled", "Microsoft Word - draft.docx", "paper_final.pdf", "10.1093/x"):
        assert document_name(file, useless, {}) == "smith 2024"


def test_paper_is_cited_whole_without_its_reference_list():
    out = annotate_library_document(
        pages("Intro\nReferences to earlier work", "Results", "Discussion\nReferences\n1. Jones",
              "2. Lee\nAppendix A\nMethods"),
        "Paper", "https://doi.org/x", outline=[(0, "1 Intro"), (1, "2 Results"), (2, "3 Discussion")],
    )
    assert [d.page_content for d in out] == [
        "Intro\nReferences to earlier work", "Results", "Discussion", "Appendix A\nMethods"]
    assert all("chapter_number" not in d.metadata and d.metadata["chapter_url"] for d in out)


def test_length_or_books_json_decides_book_or_paper():
    outline = [(0, "1 A"), (2, "2 B"), (4, "3 C")]
    def kind(count, **options):
        out = annotate_library_document(pages(*["text"] * count), "T", outline=outline, **options)
        return out[0].metadata["doc_type"], out[0].metadata.get("chapter_name")
    assert kind(5) == ("paper", None) and kind(60) == ("book", "A")
    assert kind(5, kind="book") == ("book", "A") and kind(60, kind="paper") == ("paper", None)


def test_book_gets_chapters_from_its_bookmarks():
    outline = [(0, "Contents"), (2, "Chapter 1: Basics"), (30, "2. Arrays"), (50, "Epilogue"), (69, "Index")]
    out = annotate_library_document(pages(*["text"] * 70), "Book", outline=outline)
    found = {(d.metadata.get("chapter_number"), d.metadata.get("chapter_name")) for d in out}
    assert found == {(1, "Basics"), (2, "Arrays"), (None, "Epilogue")}  # no contents, no index


def test_folder_ingestion_keeps_books_apart_and_reports_bad_files(tmp_path, monkeypatch, capsys):
    titles = chapters._load_catalog()["chapters"]
    main = pages(*(f"{n}\n{titles[str(n)]['name']}\nBody of the chapter. FIGURE 2.4. Sugars." for n in (1, 2, 3)))
    texts = {
        "a_paper.pdf": pages("FIGURE 2.4. A squid."),
        "b_same_title.pdf": pages("Other text", title="A stored paper title"),
        "c_same_title.pdf": pages("More text", title="A stored paper title"),
        "d_main.pdf": main,
        "e_scan.pdf": pages(" "),
        "f_main_copy.pdf": main,
    }
    for name in texts:
        (tmp_path / name).write_text("x")
    (tmp_path / "books.json").write_text(json.dumps({"a_paper.pdf": {"title": "Squid", "url": "u"}}))
    monkeypatch.setattr(ingest, "load_documents", lambda path: texts[path.name])
    monkeypatch.setattr(ingest, "read_outline", lambda path: [])
    chunks = ingest.IngestionPipeline(
        IngestionConfig(project_root=ROOT, pdf_path=tmp_path, chroma_dir=tmp_path)
    ).build_chunks()
    names = {c.metadata["book_name"] for c in chunks}
    assert names == {"Squid", "A stored paper title", "A stored paper title (c_same_title)", CATALOG.book_name}
    assert [c.metadata["chunk_index"] for c in chunks] == list(range(len(chunks)))
    squid = [c for c in chunks if c.metadata["book_name"] == "Squid"]
    assert [c.page_content for c in squid] == ["[Squid]\nFIGURE 2.4. A squid."]  # not the textbook's figure
    assert any("nine common monosaccharides" in c.page_content for c in chunks)
    printed = capsys.readouterr().out
    assert "4 of 6 files read" in printed and "skipped e_scan.pdf" in printed and "second copy" in printed


# Answers -----------------------------------------------------------------------------------


def test_sources_are_labelled_by_book():
    context = build_context(DOCS, CATALOG)
    assert "[SOURCE 1 | Chapter 3: Oligosaccharides and Polysaccharides]" in context
    assert "[SOURCE 2 | Array Methods: A Guide, Chapter 3: Printing]" in context
    assert "[SOURCE 3 | Squid enzymes]" in context


def cite(*ids):
    return RAGResponse(answer="x", sources=[SourceCitation(source_id=n) for n in ids])


def test_several_sources_are_numbered_with_the_textbook_first():
    text = "Zero [SOURCE 3]. One [SOURCE 2, 1]. Two [SOURCE 3]. Three [SOURCE 3][SOURCE 3]. See SOURCE 2."
    linked = link_inline_citations(text, DOCS, CATALOG)
    assert linked == (
        "Zero (Paper 1). One (Book 1, Ch. 3; Book 2, Ch. 3). Two. Three (Paper 1). See Book 2, Chapter 3."
    )
    chat = [type("M", (), {"role": r, "content": c, "question_for_model": c}) for r, c in (("user", "q"), ("assistant", linked))]
    assert build_conversation_history(chat)[0][1].startswith("Zero. One. Two. Three. See")


def test_one_book_keeps_plain_chapters_and_one_paper_is_numbered():
    assert link_inline_citations("A [SOURCE 1].", DOCS, CATALOG) == "A (Ch. 3)."
    assert link_inline_citations("A [SOURCE 2].", DOCS, CATALOG) == "A (Ch. 3)."  # Sources names the book
    assert link_inline_citations("A [SOURCE 3].", DOCS, CATALOG) == "A (Paper 1)."


def test_sources_list_uses_the_same_numbers():
    sources = build_citations(DOCS, cite(3, 2, 1), CATALOG)
    names = number_sources("x", DOCS, sources, CATALOG)
    assert names == {CATALOG.book_name: "Book 1", BOOK["book_name"]: "Book 2", "Squid enzymes": "Paper 1"}
    assert sources[1].chapter_url is None  # not the textbook's link for its Chapter 3
    sources = [s.model_copy(update={"label": names[s.book_name]}) for s in sources]
    lines = format_display_answer("A", best_source(sources)).splitlines()
    assert [line for line in lines if line.startswith("- ")] == [
        f"- **Book 1:** *{CATALOG.book_name}*, Chapter 3: Oligosaccharides and Polysaccharides",
        "- **Book 2:** *Array Methods: A Guide*, Chapter 3: Printing",
        "- **Paper 1:** *Squid enzymes*",
    ]
    assert number_sources("x", DOCS, build_citations(DOCS, cite(1), CATALOG), CATALOG) == {}


def test_limits_count_each_book_and_only_the_textbook_is_routed():
    assert [_chapter(d) for d in DOCS] == [3, None, None]
    many = [(Document(page_content=str(i), metadata=PAPER), 9.0 - i) for i in range(4)] + [(DOCS[0], 1.0)]
    assert [d.page_content for d, _ in _diversify(many, 3, 2)] == ["0", "1", "main"]
