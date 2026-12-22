from langchain_core.documents import Document

from ingestion.chunker import chunk_documents
from ingestion.sections import build_section_documents

META = {"section": "chapter", "chapter_number": 9, "chapter_name": "N-Glycans",
        "chapter_url": "https://www.ncbi.nlm.nih.gov/books/NBK579964/", "book_name": "B"}
LONG = "x" * 100  # caption lines are longer than body lines


def page(n, text):
    return Document(page_content=text, metadata={**META, "page": n})


OPENER = "\n".join([
    "9", "N", "N-Glycans", "Pamela Stanley and Others",
    "DISCOVERY AND BACKGROUND",
    "SYNTHESIS OF N-GLYCANS IN EUKARYOTES",
    "Synthesis of the Dolichol-Linked Precursor",
    "ACKNOWLEDGMENTS", "FURTHER READING",
    "-Glycans are covalently attached to protein at asparagine residues.",
])
PAGE2 = "\n".join([
    "DISCOVERY AND BACKGROUND",
    "The linkage was discovered in ovalbumin (Figure 9.1).",
    "Sentence that continues on the next",
])
PAGE3 = "\n".join([
    f"FIGURE 9.1. Types of N-glycans {LONG}",
    "end of caption.",
    "page and finishes here.",
    "SYNTHESIS OF N-GLYCANS IN EUKARYOTES",
    "Synthesis of the Dolichol-Linked Precursor",
    "Dolichol is a polyisoprenoid lipid that carries the precursor glycan in the ER.",
    "ACKNOWLEDGMENTS",
    "The authors thank many people.",
    "FURTHER READING",
    "Smith J, Jones K. 2020. A paper about N-glycans. J Biol Chem 1: 1-10. doi: 10.1/abc",
])


def build(**kw):
    other = Document(page_content="Glossary text", metadata={"section": "glossary"})
    return build_section_documents([page(1, OPENER), page(2, PAGE2), page(3, PAGE3), other], **kw)


def test_sections_follow_the_chapter_outline():
    docs = build(captions="inline")
    titles = [d.metadata.get("section_title") for d in docs if d.metadata.get("section") == "chapter"]
    assert titles == [
        None,
        "DISCOVERY AND BACKGROUND",
        "SYNTHESIS OF N-GLYCANS IN EUKARYOTES > Synthesis of the Dolichol-Linked Precursor",
    ]
    assert docs[-1].metadata["section"] == "glossary"  # non-chapter docs pass through


def test_drop_cap_restored_and_back_matter_dropped():
    docs = build(captions="inline")
    text = "\n".join(d.page_content for d in docs)
    assert docs[0].page_content.startswith("N-Glycans are covalently attached")
    assert "doi:" not in text and "The authors thank" not in text
    kept = build(captions="inline", drop_back_matter=False)
    assert "doi:" in "\n".join(d.page_content for d in kept)


def test_caption_modes():
    inline = build(captions="inline")[1].page_content
    assert "FIGURE 9.1" in inline

    placed = build(captions="with_reference")[1].page_content
    lines = placed.splitlines()
    cite = next(i for i, line in enumerate(lines) if "(Figure 9.1)" in line)
    assert lines[cite + 1].startswith("[FIGURE 9.1.")
    # the sentence split by the caption across the page break is whole again
    assert "continues on the next\npage and finishes here." in placed

    separate = build(captions="separate")
    caption_docs = [d for d in separate if d.metadata.get("content_type") == "caption"]
    assert len(caption_docs) == 1
    assert caption_docs[0].metadata["section_title"] == "DISCOVERY AND BACKGROUND > Figure 9.1"


def test_chunk_header_includes_section():
    class Cfg:
        chunk_size, chunk_overlap = 500, 50
        chunking, captions, drop_back_matter = "section", "inline", True

    chunks = chunk_documents([page(1, OPENER), page(2, PAGE2), page(3, PAGE3)], Cfg)
    assert any(
        c.page_content.startswith("[Chapter 9: N-Glycans > SYNTHESIS OF N-GLYCANS IN EUKARYOTES > ")
        for c in chunks
    )


def test_page_mode_is_unchanged():
    class Cfg:
        chunk_size, chunk_overlap, chunking = 500, 50, "page"

    chunks = chunk_documents([page(2, PAGE2)], Cfg)
    assert chunks[0].page_content.startswith("[Chapter 9: N-Glycans]\n")
