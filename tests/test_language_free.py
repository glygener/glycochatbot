"""Questions in other languages with the free option: fixed replies instead of the small model's own."""

import pytest

from rag.generator import DOUBT, MessagePlan
from rag.language import LANGUAGES, LANGUAGES_ANSWER
from rag.pipeline import MORE_CONTEXT_ANSWER, NOT_FOUND_ANSWER, OFF_TOPIC_ANSWER, _why_not
from rag.replies import _REPLIES, NOT_FOUND, OFF_TOPIC, SAVED, reply_in
from test_follow_ups import pipeline_with
from test_preferences import planner

READ = {"stands_alone": True, "queries": ["chitin structure"], "language": "Spanish", "english": "What is chitin?"}


@pytest.fixture(autouse=True)
def free_option(monkeypatch):
    monkeypatch.setenv("LLM_OPTION", "free")


def free(**reply):
    return planner({**READ, **reply})


def test_every_language_has_its_replies():
    assert {*_REPLIES, "English"} == set(LANGUAGES)
    texts = [text for replies in _REPLIES.values() for text in replies]
    assert len(set(texts)) == 3 * len(_REPLIES) and all(texts)
    assert reply_in("Brazilian Portuguese", SAVED) == reply_in("Portuguese", SAVED)
    assert reply_in("English", SAVED) == reply_in("", OFF_TOPIC) == ""


def test_replies_are_never_written_by_the_small_model():
    own = "La quitina es un polímero."
    found = free(reply=own).plan_alone("¿Qué es la quitina?", translate=True)
    assert _why_not(found)[0] == reply_in("Spanish", NOT_FOUND)
    assert free(english="QUESTION: What is chitin?").plan_alone("¿Qué es?", translate=True).english == "What is chitin?"
    off = free(queries=[], reply=own).plan_alone("¿Quién ganó?", translate=True)
    assert off.off_topic and _why_not(off)[0] == reply_in("Spanish", OFF_TOPIC)
    unclear = free(stands_alone=False, queries=[], reply=own).plan_alone("¿Por qué?", translate=True)
    assert unclear.follow_up and unclear.reply == reply_in("Spanish", NOT_FOUND)
    kept = free(queries=[], preferences_add=["Answer in Spanish."], preferences_only=True).plan_alone(
        "Responde siempre en español", translate=True)
    assert kept.only_preferences and kept.reply == reply_in("Spanish", SAVED)
    about = {"queries": [], "about": True}
    assert free(**about, reply="Hablo 31 idiomas.").plan_alone("¿Qué idiomas hablas?", translate=True).reply == "Hablo 31 idiomas."
    assert free(**about).plan_alone("¿Qué idiomas hablas?", translate=True).reply == LANGUAGES_ANSWER


@pytest.mark.parametrize("question, english, full", [
    ("Which enzyme makes chitin?", "Which enzyme synthesizes it?", "Which enzyme makes chitin?"),
    ("Which enzyme synthesizes it?", "Which enzyme synthesizes it?", "Which enzyme synthesizes it? (chitin synthase)"),
    ("¿Qué enzima la sintetiza?", "Which enzyme synthesizes chitin?", "Which enzyme synthesizes chitin?"),
])
def test_follow_up_is_searched_with_its_topic(question, english, full):
    read = free(stands_alone=False, question=question, english=english, queries=["chitin synthase"])
    read = read.plan_message("¿Qué enzima la sintetiza?", "1. ¿Qué es la quitina?", translate=True)
    assert isinstance(read, MessagePlan) and (read.follow_up, read.question) == (True, full)


def test_only_the_free_option_gets_the_short_instructions(monkeypatch):
    asked = []
    for option in ("openai", "free"):
        monkeypatch.setenv("LLM_OPTION", option)
        generator = free()
        invoke = generator._planner.invoke
        generator._planner.invoke = lambda m, invoke=invoke: asked.append(getattr(m, "messages", m)) or invoke(m)
        generator.plan_alone("¿Qué es la quitina?", translate=True)
    (_, user), (system, small) = asked
    assert "- off-topic: " in user.content and "must start with two more fields" not in str(asked[0])
    assert "must start with two more fields" in system.content and small.content == "QUESTION:\n¿Qué es la quitina?"


def test_doubtful_message_is_english_unless_the_model_says_so():
    english = free(not_english=False).plan_alone("Lektine", ["lektine"], translate=DOUBT)
    assert (english.english, english.language, english.reply) == ("", "", "")
    spanish = free(not_english=True).plan_alone("glicanos?", ["glicanos"], translate=DOUBT)
    assert (spanish.english, spanish.language) == ("What is chitin?", "Spanish")
    assert spanish.reply == reply_in("Spanish", NOT_FOUND)


def test_language_without_fixed_replies_gets_the_english_ones():
    """Always the message first, then the note on the language."""
    note = "\n\nYour question seems to be in Swahili, which may not be supported."
    found = free(language="Swahili").plan_alone("Lektini ni nini?", translate=True)
    assert _why_not(found)[0].startswith(NOT_FOUND_ANSWER + note)
    off = free(language="Swahili", queries=[]).plan_alone("Nani alishinda?", translate=True)
    assert _why_not(off)[0].startswith(OFF_TOPIC_ANSWER + note)
    unclear = free(language="Swahili", stands_alone=False, queries=[]).plan_alone("Kwa nini hivyo?", translate=True)
    answer = pipeline_with({}, unclear).ask("Kwa nini hivyo? Lektini", question="¿Kwa nini hivyo?").answer
    assert answer.startswith(MORE_CONTEXT_ANSWER + note)
