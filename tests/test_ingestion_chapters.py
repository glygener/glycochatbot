from langchain_core.documents import Document

from ingestion import chapters
from ingestion.chunker import chunk_documents

from conftest import ROOT

chapters.find_project_root = lambda *a, **k: ROOT
chapters._load_catalog.cache_clear()


def pages(*texts):
    return [Document(page_content=t, metadata={"page": i}) for i, t in enumerate(texts)]


TOC = "Contents\n1 Historical Background and Overview\n2 Monosaccharide Diversity\n3 Oligosaccharides and Polysaccharides\n9 N-Glycans\n"


def test_pdf_pages_get_chapters_in_order_and_toc_is_dropped():
    docs = pages(
        "Preface\nThis book...",
        TOC,
        "1 Historical Background and Overview\nAjit Varki\nWHAT IS GLYCOBIOLOGY?",
        "Body of chapter 1 mentions\n9 N-Glycans\nin passing.",  # not an opener: chapter 2 expected
        "2\nM\nMonosaccharide Diversity\nAuthors",
        "More chapter 2 text.",
    )
    out = chapters.annotate_documents(docs)
    labels = [(d.metadata["section"], d.metadata.get("chapter_number")) for d in out]
    assert labels == [
        ("front_matter", None),
        ("chapter", 1), ("chapter", 1), ("chapter", 2), ("chapter", 2),
    ]
    assert out[3].metadata["chapter_url"] == "https://www.ncbi.nlm.nih.gov/books/NBK579981/"


def test_back_matter_glossary_study_guide_and_index():
    docs = [Document(page_content=f"{n}\nX\n{chapters._load_catalog()['chapters'][str(n)]['name']}\nbody",
                     metadata={"page": n}) for n in range(1, 61)]
    docs += pages("Glossary\nAglycone: ...", " Study Guide", "CHAPTER 9: N-GLYCANS\n1. Why?", " Index\nA\nABO, 168")
    out = chapters.annotate_documents(docs)
    tail = [(d.metadata["section"], d.metadata.get("chapter_number")) for d in out[60:]]
    assert tail == [("glossary", None), ("study_guide", None), ("study_guide", 9)]  # index dropped
    assert out[60].metadata["chapter_url"] == "https://www.ncbi.nlm.nih.gov/books/NBK579967/"


def test_text_corpus_still_supported():
    text = (
        "Front matter\n\nEssentials of Glycobiology, Fourth Edition\n9\nN-Glycans\n"
        "N-glycans are covalently attached to protein at asparagine residues.\n"
    )
    out = chapters.annotate_documents([Document(page_content=text, metadata={"page": 0, "page_label": "extracted"})])
    assert out[-1].metadata["chapter_number"] == 9
    assert out[-1].metadata["page_label"] == "Chapter 9"


def test_chunks_carry_chapter_heading():
    class Cfg:
        chunk_size = 200
        chunk_overlap = 20

    doc = Document(page_content="Essentials of Glycobiology, Fourth Edition\nN-glycans are attached to Asn.",
                   metadata={"chapter_number": 9, "chapter_name": "N-Glycans", "section": "chapter"})
    chunk = chunk_documents([doc], Cfg)[0]
    assert chunk.page_content.startswith("[Chapter 9: N-Glycans]\n")
    assert "Essentials of Glycobiology, Fourth Edition" not in chunk.page_content
