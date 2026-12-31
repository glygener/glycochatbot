"""Is a question written in another language than English?

The books and the search are in English, so such a question is searched in English. Only frequent
words and the script are looked at, which needs no model. English questions must never be taken for
another language: they go on exactly as before.
"""

import re
from collections.abc import Sequence

# Only words that other languages do not share ("in", "is", "me", "to" and "on" are left out).
_ENGLISH = frozenset(
    "the of and are what which how why who where when does did can could would should for from with by "
    "that this these those it its they their been have has had explain describe compare list between about "
    "into there than then you your my we our define discuss outline role function structure".split()
)
# Frequent words of other languages. Left out: words with a meaning in English or in names and terms
# ("die", "de novo", "in vivo", "van", "la", "el").
_OTHER = frozenset(
    # Spanish, Portuguese, French, Italian, Romanian
    "cuál cuáles quién cuándo dónde los las una unos unas es son del por para están está idiomas principales "
    "qual quais quem são é uma uns umas não pela pelo você principais que o os por "
    "che cos quale quali perché dove gli della delle degli dello nella nelle lingue sono di "
    "quel quelle quels quelles qu les des une où pourquoi dans avec ne langues "
    "ce este sunt care limbi nu tipuri principalele "
    # German, Dutch, Swedish, Danish, Norwegian
    "wie warum welche welcher welches wer wann ein eine einer und oder nicht kein können mit zwischen für von "
    "zum zur bei woran wodurch bitte sprachen "
    "wat hoe waarom welke waar zijn een het niet geen voor tussen talen kunnen belangrijkste "
    "vad hur varför vilka vilken och för inte språk hvad hvordan hvorfor hvilke hva og ikke mellom sprog er de "
    # Polish, Czech, Finnish, Hungarian, Turkish, Indonesian, Vietnamese
    "co jak dlaczego są które jaka jakie jaki nie języki proč jaké jaký jazyky "
    "miten miksi mitkä ovat kieliä eivät mi az hogyan miért milyen melyek nem nyelveken "
    "nasıl neden hangi ve ile nelerdir dilleri apa bagaimana mengapa adalah yang saja itu tidak bahasa jenis "
    "là gì như nào tại sao các những ngôn ngữ không loại".split()
) - {"o", "os", "es", "e", "von", "de", "mi", "co", "care", "ce", "er", "nu", "az", "des", "di"}
# In no English text, so they count double ("Co to jest chityna?").
_SURE = frozenset(
    "qué cómo sind ist jest är jsou nedir mitä mikä explica explique expliquez erkläre spiega este "
    "quitina chitina hvad hva wat vad jaké".split()
)
# Short words that count only together with another sign: also parts of English names and terms.
_WEAK = frozenset("o os es e de mi co care ce er nu az des di la le el il en un ist je te a i ha".split())
# Letters that names in English texts hardly have ("ł", "ș", "ő", "ğ", "ế"); "é", "ö" and "ü" are no sign.
_RARE = re.compile(r"[ąćęłńśźżěřůďťňșțăőűğışạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹđơư]")
_WORD = re.compile(r"[^\W\d_]+")
# "What is ..." in Czech, Hungarian, Romanian: only short words, so only at the start.
_STARTS = re.compile(r"^\W*(?:co (?:je|to)|mi az?|ce e|de ce)\b", re.I)

# Tested with real questions; keep in step with tests/test_language.py.
LANGUAGES = (
    "Arabic", "Bengali", "Chinese", "Czech", "Danish", "Dutch", "English", "Finnish", "French", "German", "Greek",
    "Hebrew", "Hindi", "Hungarian", "Indonesian", "Italian", "Japanese", "Korean", "Marathi", "Norwegian", "Polish",
    "Portuguese", "Romanian", "Russian", "Spanish", "Swedish", "Tamil", "Thai", "Turkish", "Ukrainian", "Vietnamese",
)
LANGUAGES_ANSWER = (
    f"You can ask your questions in {len(LANGUAGES)} languages: {', '.join(LANGUAGES[:-1])}, and {LANGUAGES[-1]}. "
    "Other languages may also work.\n\nI answer in the language of your question. My answers come from the English "
    "textbook *Essentials of Glycobiology, Fourth Edition*."
)
_OTHER_NAMES = ("Mandarin", "Cantonese", "Flemish")  # also for listed languages


def not_listed(language: str) -> str:
    """For a question without an answer, in a language that was not tested; nothing for the others."""
    if not language or any(name in language for name in (*LANGUAGES, *_OTHER_NAMES)):
        return ""
    return (
        f"Your question seems to be in {language}, which may not be supported. You can ask your questions in "
        f"{len(LANGUAGES)} languages: {', '.join(LANGUAGES[:-1])}, and {LANGUAGES[-1]}."
    )


# Letters of other scripts. Greek is no sign by itself: α and β are part of glycan names.
_SCRIPT = re.compile(
    r"[\u0400-\u052f\u0530-\u08ff\u0900-\u0dff\u0e00-\u0fff\u1000-\u10ff\u1100-\u11ff\u1200-\u137f"
    r"\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]"
)
_GREEK_WORD = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]{3,}")


def other_language(text: str) -> bool:
    """True if ``text`` is plainly not English; False when in doubt."""
    words = [w.lower() for w in _WORD.findall(text)]
    english = sum(w in _ENGLISH for w in words)
    if len(_SCRIPT.findall(text)) >= 2 or _GREEK_WORD.search(text) and not english:
        return english < 2  # not an English question about a foreign word
    signs = sum(2 if w in _SURE else 1 for w in words if w in _SURE or w in _OTHER or _RARE.search(w))
    if not signs and "¿" not in text and not _STARTS.match(text):
        return False
    other = signs + sum(w in _WEAK for w in words) + 2 * ("¿" in text) + bool(_STARTS.match(text))
    return other > english and (other >= 2 or english == 0)


_SENTENCE = re.compile(r"[.?!;\n]+")
_QUOTED = re.compile(r"[\"“«][^\"”»]*[\"”»]|(?<!\w)['‘][^'’]*['’](?!\w)")


def in_doubt(text: str, unknown: Sequence[str] = ()) -> bool:
    """True if ``text`` may be in another language, so that the planner has to decide.

    ``unknown``: its words that neither the books nor the embedding model know ("N-glicanos?"). Such
    a message waits for the planner anyway, because of its spelling. False if the main question is
    in English ("What are lectins? Responde en español")."""
    if other_language(text):
        return False
    english = other = 0
    for sentence in _SENTENCE.split(_QUOTED.sub(" ", text)):
        words = [w.lower() for w in _WORD.findall(sentence)]
        plain = sum(w in _ENGLISH for w in words)
        signs = sum(2 if w in _SURE else 1 for w in words if w in _SURE or w in _OTHER or _RARE.search(w))
        if plain >= 2 and not signs:
            return False
        english, other = english + plain, other + signs
    return bool(unknown) and not english or other >= 2 and 2 * other >= english


def back_to_english(message: str, history: str) -> bool:
    """True for an English message after an exchange in another language, whose language the answer
    would otherwise often keep. Never in a chat that is all in English."""
    english = any(w.lower() in _ENGLISH for w in _WORD.findall(message)) and not other_language(message)
    return english and other_language(history.rsplit("User: ", 1)[-1])
