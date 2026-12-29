"""Questions about the tutor itself ("Who are you?", "What can you do?").

They are answered with a fixed introduction: the book has nothing on them, so the
normal search could only reply that it found no information. When books or papers are added to
the corpus, name them here and in the welcome texts: chatbotData.json (React) and WELCOME in
apps/frontend/src/app.py (Streamlit).
"""

import re

from rag.language import LANGUAGES, LANGUAGES_ANSWER

ABOUT_ANSWER = (
    "I am **GlyGen Tutor**, an AI glycobiology tutor. My answers come from "
    "the textbook *Essentials of Glycobiology, Fourth Edition*.\n\n"
    "I can help you:\n\n"
    "- **Learn the basics**, such as monosaccharides, glycosidic bonds, and lectins\n"
    "- **Follow a process step by step**, such as how N-glycans are made and processed\n"
    "- **Compare topics**, such as N-linked and O-linked glycosylation\n"
    "- **Connect glycans to health and disease**, such as congenital disorders of glycosylation\n\n"
    "My answers point to the chapters they come from, so you can read further. You can "
    "also ask follow-up questions about an earlier answer, and ask in other languages, "
    "such as Spanish, Hindi, or Chinese.\n\n"
    "To get started, try asking: *What are N-glycans, and why are they important?*"
)

# Words that may come before the question itself ("Hi, can you tell me who you are?").
_LEAD_IN = (
    r"(?:(?:hi|hello|hey|ok|okay|so|and|well|please|sorry|excuse me|good (?:morning|afternoon|evening))"
    r"(?: there)?\s+)*"
    r"(?:(?:can|could|would|will) you (?:please )?(?:tell me|explain|say)\s+"
    r"|(?:please )?tell me\s+|i (?:want|would like) to know\s+|may i (?:know|ask)\s+)?"
)
_SELF = r"(?:glygen tutor|this (?:chat ?bot|bot|tutor|assistant|app|tool))"
# The whole message must match, so "What can you tell me about lectins?" or "Who are you and
# what is a lectin?" still goes to the textbook search.
_ABOUT_RE = re.compile(
    _LEAD_IN + r"(?:"
    r"(?:who|what)(?: exactly)? (?:are|r) (?:you|u)(?: exactly)?"
    r"|(?:who|what) (?:you|u) are"
    r"|what(?: is|s) your (?:name|purpose|role|job|function)|what your (?:name|purpose|role) is"
    r"|do you have a name"
    r"|(?:about )?yourself|about you|(?:introduce|describe|explain) yourself"
    r"|(?:can|could) you (?:please )?(?:introduce|describe|explain) yourself"
    r"|what (?:can|do) you (?:do|answer)|what you (?:can )?do"
    r"|what (?:else )?can you help(?: me)?(?: with)?|how (?:can|do|could) you help(?: me)?"
    r"|what are you (?:for|able to do|capable of)"
    r"|what (?:kind|type|sort)s? of questions (?:can|do) you answer"
    r"|what (?:kind|type|sort)s? of questions can i ask(?: you)?|what (?:can|should) i ask(?: you)?"
    r"|are you (?:an? )?(?:ai|bot|chat ?bot|robot|human|person|real person|tutor|teacher)"
    r"|(?:who|what) is " + _SELF + r"|what (?:does|can) " + _SELF + r" do"
    r")(?: please)?",
    re.I,
)


# "What languages do you support?", "Can I ask in a language other than English?": only words of such
# a question, so "Answer in Spanish from now on" and "Which language is the book in?" go on as usual.
_LANGUAGE_WORDS = frozenset(
    "what which how many all any other another different the a in is are do does did can could you u your i we "
    "one than from also supported support supports speak speaks understand understands know available ask asked "
    "question questions be use write type chat answer reply respond talk to me with besides and or there "
    "language languages glygen tutor this chatbot bot app please tell hi hello".split()
) | {name.lower() for name in LANGUAGES}
_ASKS_LANGUAGE = re.compile(r"^(?:(?:hi|hello) )?(?:what|which|how many|in (?:what|which)|do|does|can|could|are|is|tell)\b")
_SPEAKS = re.compile(r"\b(?:do|does|can|could) (?:you|u|glygen tutor|this chatbot) (?:also )?(?:speak|understand|support|know)\b")


def is_language_question(question: str) -> bool:
    """True when the whole message asks which languages the tutor understands."""
    text = " ".join(re.sub(r"[^\w\s]", " ", (question or "").lower()).split())
    words = text.split()
    if not words or not set(words) <= _LANGUAGE_WORDS or not _ASKS_LANGUAGE.match(text):
        return False
    named = any(name.lower() in words for name in LANGUAGES)
    return bool({"language", "languages"} & set(words)) or named and bool(_SPEAKS.search(text))


def about_answer(question: str) -> str:
    return LANGUAGES_ANSWER if is_language_question(question) else ABOUT_ANSWER


def is_about_question(question: str) -> bool:
    """True when the whole message asks who the tutor is, what it can do or which languages it knows."""
    if is_language_question(question):
        return True
    text = re.sub(r"['’`]", "", question or "")
    text = " ".join(re.sub(r"[^\w\s]", " ", text).split())
    return bool(_ABOUT_RE.fullmatch(text))
