from rag.chapter_catalog import load_catalog

from conftest import ROOT

catalog = load_catalog(str(ROOT))


def test_every_chapter_has_its_own_ncbi_link():
    assert len(catalog.chapters) == 60
    urls = [c.url for c in catalog.chapters.values()]
    assert len(set(urls)) == 60
    assert all(u.startswith("https://www.ncbi.nlm.nih.gov/books/NBK") for u in urls)


def test_issue_chapter_links():
    # Links named in issues #40, #45 and #46.
    assert catalog.get(9).url == "https://www.ncbi.nlm.nih.gov/books/NBK579964/"
    assert catalog.get(10).url == "https://www.ncbi.nlm.nih.gov/books/NBK579921/"
    assert catalog.get(23).url == "https://www.ncbi.nlm.nih.gov/books/NBK579942/"
    assert catalog.get("1").name == "Historical Background and Overview"


def test_query_routing_for_issue_questions():
    assert catalog.match_query("what are n-glycans")[0] == 9
    assert catalog.match_query("What are N-linked glycans?")[0] == 9
    assert catalog.match_query("what are o-glycans")[0] == 10
    assert catalog.match_query("What are fungi")[0] == 23


def test_longest_match_wins_and_no_false_routes():
    assert catalog.match_query("Describe C-type lectins")[0] == 34
    assert catalog.match_query("What is glycosylation?") == []
    assert catalog.match_query("") == []
    # "mucin" must not match inside an unrelated longer word
    assert 10 not in catalog.match_query("mucinous adenocarcinoma")
