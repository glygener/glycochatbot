from session.helpers import enrich_query_with_history
from session.store import MessageRecord


def history():
    return [MessageRecord(id="1", session_id="s", role="user", content="what are n-glycans",
                          citations_json=None, created_at="t")]


def test_unrelated_question_is_not_polluted_by_history():
    # "with" and "site" contain "it"; the old substring check appended the prior question.
    for q in ("How do proteins interact with lectins?", "What is a glycosylation site?"):
        assert enrich_query_with_history(q, history()) == q


def test_short_question_without_a_topic_gets_history():
    assert "what are n-glycans" in enrich_query_with_history("Why not?", history())


def test_real_follow_up_gets_history():
    out = enrich_query_with_history("Tell me more about it", history())
    assert "what are n-glycans" in out
