from langchain_core.documents import Document

from rag.context_builder import build_context
from rag.generator import requested_count
from rag.overlap import GAP, REST, drop_near_duplicates, keep_rest, trim_overlaps

A = ("Monosaccharides are the building blocks of glycans. There are nine common monosaccharides "
     "found in vertebrate glycoconjugates. Once incorporated into a glycan, these nine monosaccharide "
     "building blocks can be further modified to generate additional sugar structures. ")
B_NEW = ("Glucuronic acid can be epimerized at C-5 to generate iduronic acid, and many more "
         "monosaccharides exist in glycoconjugates from other species and as metabolic intermediates.")


def doc(text, chapter=2):
    return Document(page_content=f"[Chapter {chapter}: Monosaccharide Diversity]\n{text}",
                    metadata={"chapter_number": chapter})


def test_overlapping_text_is_shown_once_and_new_text_kept():
    first = doc(A)
    second = doc(A[-120:] + B_NEW)  # starts with the end of the first chunk (chunk overlap)
    docs, origin = trim_overlaps([first, second])
    assert docs[0] is first  # the higher-ranked chunk keeps its full text
    trimmed = docs[1].page_content
    assert trimmed.startswith("[Chapter 2: Monosaccharide Diversity]\n")  # heading kept
    assert A[-120:].strip() not in trimmed and B_NEW in trimmed and GAP.strip() in trimmed
    assert origin[id(docs[1])] is second and docs[1].metadata == second.metadata
    context = build_context(docs)
    assert context.count("nine monosaccharide building blocks") == 1


def test_chunk_with_nothing_new_is_dropped_and_unrelated_chunks_untouched():
    first, repeat, other = doc(A), doc(A[20:]), doc(B_NEW, chapter=9)
    docs, _ = trim_overlaps([first, repeat, other])
    assert docs == [first, other]


def test_near_duplicates_give_their_slot_to_the_next_chunk():
    scored = [(doc(A), 9.0), (doc(A[10:] + " Extra."), 8.0), (doc(B_NEW), 7.0)]
    kept = drop_near_duplicates(scored)
    assert [score for _, score in kept] == [9.0, 7.0]


LAST = "Inactivation of the gene in the mouse alters responses to pain."


def test_last_sentence_of_a_near_duplicate_is_added_to_the_better_chunk():
    better, tail = doc(A), doc(A[-200:] + LAST)
    kept = drop_near_duplicates([(better, 9.0), (tail, 8.0)])
    assert [d for d, _ in kept] == [better]
    docs, origin = trim_overlaps([better])
    text = docs[0].page_content
    assert text.startswith(better.page_content.rstrip()) and text.endswith(GAP + LAST)
    assert origin[id(docs[0])] is better and REST not in docs[0].metadata


def test_last_sentence_is_kept_when_the_final_trim_drops_the_chunk():
    docs, _ = trim_overlaps([doc(A), doc(B_NEW, chapter=9), doc(A[-80:] + LAST)])
    assert len(docs) == 2 and LAST in docs[0].page_content and LAST not in docs[1].page_content


def test_kept_sentence_is_shown_once_and_only_within_its_chapter():
    # Another chunk already shows it.
    better = doc(A)
    drop_near_duplicates([(better, 9.0), (doc(A[-200:] + LAST), 8.0)])
    docs, _ = trim_overlaps([better, doc(B_NEW + " " + LAST)])
    assert build_context(docs).count(LAST) == 1
    # A passage of another chapter never gets it: the citation would be wrong.
    better = doc(A)
    drop_near_duplicates([(better, 9.0), (doc(A[-200:] + LAST, chapter=5), 8.0)])
    assert REST not in better.metadata


def test_sentence_found_by_an_extra_search_reaches_the_main_chunk():
    main, again = doc(A), doc(A)
    drop_near_duplicates([(again, 9.0), (doc(A[-200:] + LAST), 8.0)])
    keep_rest(main, again)
    keep_rest(main, again)
    assert build_context(trim_overlaps([main])[0]).count(LAST) == 1


def test_requested_count_reads_the_number_of_items_asked_for():
    assert requested_count("What are the nine most common monosaccharide building blocks?") == 9
    assert requested_count("Name four classes of glycosaminoglycans") == 4
    assert requested_count("What are the two main types of glycosylation?") == 2
    assert requested_count("List 25 lectin families") == 10  # capped
    assert requested_count("What is a glycan?") == 0
    assert requested_count("How does pH 2 affect sialic acid?") == 0


def test_list_question_gets_one_search_per_item(monkeypatch):
    from test_sub_queries import doc as sdoc, make_pipeline

    items = [f"item {i}" for i in range(9)]
    results = {"q nine types": [sdoc("main", 9)]}
    results.update({text: [sdoc(f"chunk for {text}", 10 + i)] for i, text in enumerate(items)})
    pipeline = make_pipeline(results, items, sub_queries=3, max_extra_chunks=6)
    pipeline.ask("q nine types")
    context = pipeline.generator.context
    assert all(f"chunk for {text}" in context for text in items)  # all nine, not capped at 6


def test_figure_text_becomes_a_chunk_in_the_caption_chapter(tmp_path):
    import json
    from ingestion.chunker import figure_text_documents, load_figure_text

    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "figure_text.json").write_text(
        json.dumps({"figures": {"2.4": "Figure 2.4 shows nine sugars including GalNAc.", "9.9": "absent"}}))
    figures = load_figure_text(tmp_path)
    pages = [Document(page_content="Intro text.", metadata={"chapter_number": 1}),
             Document(page_content="... FIGURE 2.4. Common monosaccharides found in vertebrates.",
                      metadata={"chapter_number": 2, "section_title": "COMMON MONOSACCHARIDES"})]
    [made] = figure_text_documents(pages, figures)  # 9.9 has no caption, so it is skipped
    assert "GalNAc" in made.page_content
    assert made.metadata["chapter_number"] == 2 and made.metadata["content_type"] == "figure_text"
    assert load_figure_text(tmp_path / "missing") == {}


def test_shipped_figure_text_names_all_nine_monosaccharides():
    import json
    from pathlib import Path

    text = json.loads((Path(__file__).parents[1] / "config" / "figure_text.json").read_text())["figures"]["2.4"]
    for name in ("Glc", "GlcNAc", "Gal", "GalNAc", "Man", "Xyl", "GlcA", "Fuc", "NeuAc"):
        assert f"({name})" in text


def test_provider_safety_refusal_becomes_a_polite_answer():
    from rag.generator import SAFETY_BLOCK_ANSWER, AnswerGenerator

    class Blocked(Exception):
        code = "bio_policy"

    gen = AnswerGenerator.__new__(AnswerGenerator)
    gen.prompt = type("P", (), {"invoke": staticmethod(lambda values: values)})()

    def refuse(messages, on_text=None):
        raise Blocked("This content was flagged for possible biological risk.")

    gen._invoke = refuse
    response = gen.generate("question", "context")
    assert response.answer == SAFETY_BLOCK_ANSWER and response.in_scope is False

    def broken(messages, on_text=None):
        raise RuntimeError("network down")

    gen._invoke = broken
    import pytest
    with pytest.raises(RuntimeError):
        gen.generate("question", "context")
