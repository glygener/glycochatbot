import dataclasses
import json
import logging
import re
import threading
import time
from collections.abc import Callable, Sequence

from langchain_core.prompts import ChatPromptTemplate
from pydantic import ValidationError

from llm.prompts import load_chat_prompts
from llm.pool import llm_slot
from llm.registry import create_chat_llm
from llm.usage import record_usage
from rag.config import RAGConfig
from rag.language import LANGUAGES_ANSWER, other_language
from rag.partial_answer import answer_so_far
from rag.prompts import HUMAN_PROMPT, SYSTEM_PROMPT
from rag.replies import NOT_FOUND, OFF_TOPIC, SAVED, reply_in
from rag.schemas import RAGResponse

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2
TEXT_INTERVAL = 0.1  # seconds between two updates of an answer that is being written

CONDENSE_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "You rewrite a user's latest message to a glycobiology tutor as one "
        "standalone search question. Use the conversation to replace references such as "
        "\"it\", \"they\", \"that\", \"the one you mentioned\" or \"your last answer\" with "
        "the actual topic. Keep the user's intent (for example a request to summarize or "
        "give an example) and keep it short. If the message is already standalone, return "
        "it unchanged. Do not answer it. Return JSON only: {{\"question\": \"...\"}}",
    ),
    ("human", "CONVERSATION:\n{history}\n\nLATEST MESSAGE:\n{question}"),
])
PLAN_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "Split a glycobiology study question into 2 to {limit} short search queries, one "
        "for each distinct part, concept, step, or side of a comparison it asks about, so a "
        "search of glycobiology books and papers can find every part. If the question asks why or how, or asks to "
        "explain, make one query about the underlying rule, definition, or mechanism. If the "
        "question refers to a formal rule, definition, or naming convention, make one query for "
        "that rule alone, without the examples the question applies it to (\"definition of D and "
        "L sugars\", not \"D configuration of fucose\"). Use the terms such texts use. Make each query short (3 to 8 words) and about one thing "
        "only: do not repeat the whole question's topic in every query, and give each named "
        "method, rule, transport step, or structure its own query. If the question asks how "
        "something is made, moved, or processed, cover the whole route: include a query for "
        "the last step, naming what carries it, where it is released, and what happens to the "
        "carrier afterwards. If it asks what controls or determines an outcome, make one query "
        "for each kind of factor: the enzymes, the supply of building blocks, the location, and "
        "how accessible the site is (for example \"accessibility of glycosylation sites\"). Do "
        "not answer it. "
        "If the question asks how something is made, one query must be about where in the cell "
        "its enzymes are and in what order they act (for proteoglycans: \"Golgi localization of "
        "heparan sulfate enzymes\"). "
        "Only if the question asks what a named glycan, antigen or epitope is, and not what it "
        "does, one query must be its name followed by its structure in sugar notation (for "
        "Lewis a: \"blood group Lewis a Galβ1-3(Fucα1-4)GlcNAc\"). "
        "If the question asks for a number of items (for example \"the nine most common "
        "monosaccharides\" or \"four classes of\"), instead make one query per item you "
        "expect, each naming that item by its full name and abbreviation together with the "
        "question's topic, for example \"N-acetylgalactosamine (GalNAc) vertebrate "
        "glycans\". These are search terms only, used to find each item. "
        "Reply in JSON: {{\"queries\": [\"...\", \"...\"]}}",
    ),
    ("human", "QUESTION:\n{question}"),
])
_PLAN_REPLY = "Reply in JSON: {{\"queries\": [\"...\", \"...\"]}}"
# Both planner calls also find what the user wants of all answers in the chat (see _preferences).
_PREFERENCES = (
    "Apart from its question, a message can state a lasting preference for the answers in this chat: "
    "their language, length, level, format, style or focus, or who the user is (\"Keep answers short "
    "from now on\", \"Always answer in Spanish\", \"Use simple words\", \"I am a high-school "
    "student\"), also next to a question (\"I'm a nurse. What are mucins?\"). What is asked "
    "of one answer only is not such a preference. Whether it is about the answer to this message or about "
    "an earlier answer that the user wants in another form (\"Explain chitin in two sentences\", \"Shorter "
    "please\", \"Give that in a table\", \"Put your first answer in bullet points\", \"This time without a list\"), it stays "
    "part of the question; also add \"style\" to the reply: a list of short instructions in English for "
    "this answer (\"Use a table.\"). If it is about the next answer (\"Answer my next question in a table\"), it is "
    "a preference in \"preferences_next\". One message can have both: \"What is mucin? In detail, and the next one in "
    "a table\" has \"style\": [\"Answer in detail.\"] and \"preferences_next\": [\"Use a table.\"]. A wish to "
    "use other knowledge than the books, or to leave out references, is not a preference either. "
    "Only if the message states, changes or withdraws a preference (\"Clear my last preference\": the one with the highest number), or asks "
    "about the preferences or styles of your answers (which ones are saved or possible, how to change them, what they "
    "apply to: \"What styles can I use?\", \"Does my style apply to all answers?\"; such a message is complete, "
    "never off-topic, and has \"preferences_only\" true), add "
    "these to the reply: \"preferences_add\": the new ones for all answers, each a short instruction in English; \"preferences_next\": those for the next answer; "
    "\"preferences_remove\": the numbers of the SAVED PREFERENCES that the user withdraws or that a new one for all answers replaces (never because of \"style\" or \"preferences_next\"); "
    "\"rest\": the message word for word without the preferences; \"preferences_only\": true if "
    "nothing else is asked, and then \"queries\" is empty. Judge and plan the rest as if it were the whole message. "
    "Preferences are for the answer only, never for your reply: write the queries, and a question that you complete, in "
    "English whatever language the answers are in. "
)
# The same call says whether the message is complete (see plan_alone).
_PLAN_ALONE = _PREFERENCES + (
    "The message comes from a chat; earlier messages, if any, are not shown. \"stands_alone\" is "
    "true if it is a complete question by itself: it names its own subject (\"What does sialidase "
    "do?\", \"How are lectins classified?\", \"What is the capital of France?\") or is just a "
    "topic (\"Heparan sulfate\"). It is false if something is missing or points back: \"Why not?\", \"Which sugar is added first?\", \"What are "
    "the symptoms?\", \"What about type O blood?\", \"Is that one larger?\", \"my first question\". "
    "If it is false, leave \"queries\" empty. A complete question that is clearly not about "
    "biology, chemistry, medicine or their methods (\"What is the capital of France?\", \"Who won "
    "the match?\") still stands alone: answer true, with \"queries\" empty. "
    "Any other complete question, also a short one, gets at least 2 queries that use different words. "
    "Reply in JSON: {{\"stands_alone\": true or false, \"queries\": [\"...\", \"...\"]}}"
)
PLAN_ALONE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", PLAN_PROMPT.messages[0].prompt.template.replace(_PLAN_REPLY, _PLAN_ALONE)),
    ("human", "QUESTION:\n{question}"),
])
# Added to the message only if it has words that neither the books nor the search model know.
_SPELLING = (
    "\n\nPOSSIBLY MISSPELLED: {words}\nAlso return \"corrected\": the question exactly as it is, with "
    "only these words changed to the correct spelling. Leave a word as it is if it may be a real "
    "name. Use the correct spelling in the queries."
)
# Only for a question in another language: the books are in English.
_IN_ENGLISH = (
    "\n\nThis message is not in English. The JSON must then always have four more fields, also if \"stands_alone\" is "
    "false. \"language\": the English name of the language that the answer should be in: the language of the message, "
    "unless the message or a saved preference asks for another one. \"english\": the message as a complete English "
    "question, without wishes for the answers, with the English scientific terms of glycobiology and, for a "
    "follow-up, with its topic from the conversation. \"about\": true only if the message asks about you, the "
    "chatbot: who you are, what you can do, or which languages you know. \"reply\": what the user gets if there is no "
    "answer from the book, translated completely into that language. It is one of these texts:\n"
    "- \"about\" is true: \"I am **GlyGen Tutor**, an AI glycobiology tutor. " + LANGUAGES_ANSWER.replace("\n\n", " ") + "\"\n"
    "- off-topic: \"I can only help with glycobiology questions. Please ask a glycobiology question.\"\n"
    "- the topic is not known: \"I need a little more context to answer this. Please ask the full question and "
    "name what it is about.\"\n"
    "- any other message: \"I could not find enough information to answer this question. Please add more context, for "
    "example the glycan, enzyme, pathway, organism, or disease.\"\n"
    "A wish for all later answers (\"from now on\", \"always\") goes into \"preferences_add\", in English, as with an "
    "English message; then also return \"saved\": \"Got it. I will keep to this in this chat.\" in that language.\n"
    "Write the queries in English, and \"ask\" in the language of the message. Judge whether the message stands alone "
    "as you would in English. Never leave \"reply\" in English, unless \"language\" is English: translate all of it."
)
# In place of the first sentence, if the app cannot tell (see ``in_doubt`` in language.py).
_IN_DOUBT = (
    "This message may be in another language than English. First decide, and always return \"not_english\": true if it "
    "is in another language, or if its main question is; false if its main question is in English, or if it is English "
    "with a misspelled word. A term alone counts as English if it is only misspelled (\"kitin\"), but not if it is the "
    "word of another language (\"glicanos\"). If it is false, add none of the further fields described here. If it is true, "
)
DOUBT = "doubt"  # for ``translate``
# Only for a small model that leaves "it" in the question (options without searches for parts).
_FILL_IN = (
    "\n\nFor a follow-up, \"question\" must not be the message itself: write the topic in place of "
    "\"it\", \"that\" or \"my first question\". Example: after a question on lectins, \"Who found "
    "them?\" becomes \"Who discovered lectins?\"."
)
# In place of _IN_ENGLISH for a small model. It wrote its own answer as the "reply", or left it in English,
# so the replies are fixed texts (see replies.py). It judges a message better by its translation.
# For the system message too, for the same reason as _FILL_FIELDS below.
_IN_ENGLISH_SMALL = (
    "\n\nThe message is not in English. The JSON must start with two more fields: \"language\", the English name of "
    "the language that the answer should be in (the language of the message, unless the message or a saved preference "
    "asks for another one), and \"english\", only the user's message translated into English, with the English scientific terms of "
    "glycobiology. Then fill all other fields as if the user had typed that English text: \"Always answer in "
    "Spanish\" is a wish for all answers (\"preferences_add\": [\"Answer in Spanish.\"], \"preferences_only\": true), "
    "\"Put it in a table\" is about an earlier answer (\"style\": [\"Use a table.\"]). Write \"question\" and the "
    "queries in English. Also add \"about\": true only if the message asks about you, the chatbot: who you are, what "
    "you can do, or which languages you know. Only then add \"reply\", with this text translated completely into the "
    "language of the message: \"I am **GlyGen Tutor**, an AI glycobiology tutor. " + LANGUAGES_ANSWER.replace("\n\n", " ") + "\""
)
_POINTS = re.compile(r"\b(?:it|its|that|this|they|them|their|those|these)\b", re.I)
# Also only for a small model: it leaves out what the reply is not shown to have. This belongs in the
# system message: next to the question, the model took it for a part of what the user wrote.
_FILL_FIELDS = (
    "\n\nThe JSON must also have \"style\", \"preferences_add\", \"preferences_next\", \"preferences_remove\" "
    "(lists), \"preferences_only\" (true or false) and \"rest\". For an ordinary question they are empty and "
    "false. Check the message for each of these:\n"
    "- How this answer or an earlier one should look (\"Describe mucins in one sentence\", \"Give that in a table\"): "
    "\"style\": [\"Use one sentence.\"]\n"
    "- A wish for all answers, alone (\"Always use bullet points\", \"Keep answers under 80 words from now on\"; it "
    "names no subject, but it is clear, so \"ask\" stays empty): \"preferences_add\": [\"Use bullet points.\"] or "
    "[\"Keep answers under 80 words.\"], \"preferences_only\": true\n"
    "- A wish for all answers next to a question (\"always\", \"all answers\", \"from now on\": \"What are mucins? Always use French.\"): \"preferences_add\": "
    "[\"Answer in French.\"], \"rest\": \"What are mucins?\"\n"
    "- A wish for the next answer (\"Answer my next question in a table\"): \"preferences_next\": [\"Use a "
    "table.\"], \"preferences_only\": true\n"
    "- \"No more French\", \"Forget my preferences\": \"preferences_remove\": the numbers of those SAVED "
    "PREFERENCES, all of them for the second, \"preferences_only\": true\n"
    "- \"Clear my last preference\": \"preferences_remove\": the highest number, \"preferences_only\": true\n"
    "- \"What are my preferences?\", \"What styles can I use?\": \"preferences_only\": true\n"
    "The words in these examples are not the user's: write what the message says, with its numbers and "
    "languages (\"under 80 words\" stays \"under 80 words\", not \"short\").\n"
    "If the question is not about biology, chemistry or medicine, \"queries\" is []."
)
# For a follow-up the call also reads the conversation (see plan_message).
_PLAN_IN_CHAT = _PREFERENCES + (
    "The user is in a running chat, and CONVERSATION shows it: older questions with the start of "
    "their answers, if any, then the latest questions with their answers. First read the latest "
    "message alone, as if there were no conversation. \"stands_alone\" is true if it is then a "
    "question that a textbook could answer: it names its own subject (\"What does sialidase do?\", "
    "\"How are lectins classified?\"), even if the conversation mentions that subject or a narrower "
    "one. It is false if something is missing or points back: \"Why not?\", \"Which sugar is added "
    "first?\", \"What about type O blood?\", \"Is that one larger?\", \"my first question\". A message "
    "that just names a topic (\"Sialidase\") stands alone too, unless it answers a question that "
    "the last answer asked the user. A message that stands alone is a complete question: never "
    "narrow it to a topic of the conversation. Any other message is a follow-up. For a follow-up, name the actual topic from the conversation in "
    "every query. It is about the latest topic that fits, unless it points to an earlier question "
    "or answer (\"my first question\"). For a complete question, ignore the conversation. "
    "\"refers_to\" lists the numbers of the questions in CONVERSATION whose answers are needed to "
    "understand or answer a follow-up; empty for a complete question. Some earlier questions are listed "
    "without their answer: it is looked up, so never ask the user for it. \"My first chat\" or \"my "
    "first message\" means question 1. \"ask\" is empty, unless you cannot tell what a follow-up is "
    "about: nothing in CONVERSATION fits it, or it points to something that is not shown, such as "
    "another chat, a file or a picture, or a question "
    "whose number is NOT SHOWN (never take another question for it). Then \"ask\" is one short, friendly question to the user "
    "for exactly what is missing (\"What was your first question about?\", \"Could you describe the "
    "figure in words?\"), and "
    "\"queries\" is empty. Only ask: never say what you cannot see, "
    "do or remember, and give no reason. The user can only type text: never ask for a file or picture, but for a "
    "description in words. Do not ask if the latest topic fits; if there are two readings, take the likelier one, "
    "because the user is shown how the message was understood. A summary of the chat is about the "
    "topics of its questions: name them in \"question\" and search for them. "
    "\"queries\" is also empty if the full question is clearly not about biology, chemistry, "
    "medicine or their methods. \"question\" is the message as "
    "one short standalone question: for a follow-up with its references and missing topic filled "
    "in, keeping what the user wants (for example a simpler explanation), otherwise unchanged. "
    "\"names_topic\" is true if the message itself names a specific glycan, molecule, enzyme, "
    "organism, disease, process or method (\"What about type O blood?\"), and false if it does not "
    "(\"Why not?\", \"Which one is larger?\"). "
    "Reply in JSON: {{\"stands_alone\": true or false, \"refers_to\": [], \"ask\": \"\", "
    "\"question\": \"...\", \"names_topic\": true or false, \"queries\": [\"...\", \"...\"]}}"
)
CHAT_PLAN_PROMPT = ChatPromptTemplate.from_messages([
    ("system", PLAN_PROMPT.messages[0].prompt.template.replace(_PLAN_REPLY, _PLAN_IN_CHAT)),
    ("human", "CONVERSATION:\n{conversation}\n\nQUESTION:\n{question}"),
])
# For options that do not run the planned searches: without the rules for splitting a question,
# which would only use up tokens. The queries still tell an off-topic question from others.
_READ_ONLY = (
    "You read a message to a glycobiology tutor before it is answered; do not answer it. \"queries\" "
    "are 1 or 2 short search queries (3 to 8 words) for a glycobiology book. "
)
READ_ALONE_PROMPT, READ_IN_CHAT_PROMPT = (
    ChatPromptTemplate.from_messages([("system", _READ_ONLY + rules + _FILL_FIELDS), prompt.messages[1]])
    for rules, prompt in ((_PLAN_ALONE, PLAN_ALONE_PROMPT), (_PLAN_IN_CHAT, CHAT_PLAN_PROMPT))
)


@dataclasses.dataclass(frozen=True)
class MessagePlan:
    """What the planner makes of a message in a running chat."""

    follow_up: bool
    question: str  # the message as a full question; as typed if it is not a follow-up
    names_topic: bool
    queries: list[str]
    refers_to: list[int] = dataclasses.field(default_factory=list)  # numbers of past questions
    off_topic: bool = False  # not about biology, chemistry or medicine: nothing to search for
    corrected: str = ""  # a follow-up as typed, with only its spelling corrected
    ask: str = ""  # what to ask the user if the conversation does not show what is meant
    preferences: list[str] | None = None  # all that hold from now on; None if nothing changed
    asked: str = ""  # with ``preferences``: the question without them
    only_preferences: bool = False  # nothing else is asked
    style: list[str] = dataclasses.field(default_factory=list)  # for the answer to this message only
    references_stay: bool = False  # the user asked for answers without references
    english: str = ""  # a question in another language, in English: this is searched
    language: str = ""  # of the answer, if the message is not in English
    reply: str = ""  # then also: what to say in this language if there is no answer
    about: bool = False  # then also: asks about the chatbot itself; ``reply`` answers it


_NUMBER_WORDS = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}
_COUNT_RE = re.compile(
    r"\b(" + "|".join(_NUMBER_WORDS) + r"|\d{1,2})\s+(?:[\w-]+\s+){0,4}?"
    r"(?:types?|kinds?|classes|families|forms|steps|stages|examples|monosaccharides|sugars|"
    r"enzymes|residues|receptors|building blocks|components|features|functions|roles|"
    r"mechanisms|groups|categories|ways|parts|members|glycans|lectins)\b",
    re.I,
)
MAX_LIST_QUERIES = 10
MAX_ASK_CHARS = 300
MAX_REPLY_CHARS = 2000
_NO_REFERENCES = re.compile(
    r"\b(?:no|not|without|omit|remove|hide|skip|stop|drop|exclude|avoid|leave out)\b.*\b(?:references?|citations?|cit(?:e|ing)|sources)\b",
    re.I,
)
# Starts a saved preference that holds for the next answer only.
NEXT_ONLY = "Next answer only: "
MAX_PREFERENCES = 10  # per chat; the oldest go first
MAX_PREFERENCE_CHARS = 200


def preferences_block(preferences: Sequence[str], style: Sequence[str] = ()) -> str:
    """For the prompt of the answer, before the question; empty without preferences and style.

    ``preferences`` hold for the whole chat, ``style`` for this answer: it goes first."""
    parts = []
    if preferences:
        parts.append("USER PREFERENCES FOR ALL ANSWERS IN THIS CHAT:\n" + "\n".join(f"- {p}" for p in preferences))
    if style:
        parts.append("STYLE THAT THE USER WANTS FOR THIS ANSWER ONLY:\n" + "\n".join(f"- {p}" for p in style))
    if not parts:
        return ""
    rules = (
        "Follow this, also where it differs from the rules on voice, answer style and length: for "
        "a short answer, keep only what matters most. "
    )
    if style and preferences:
        rules += (
            "Where the two lists conflict, the style for this answer wins; the rest still holds. "
            "A wish for detail or a longer answer sets aside any limit on length in the first list. "
        )
    if style:
        rules += (
            "If the message asks for an earlier answer in another form, give what that answer says, as far "
            "as the sources support it, in the new form. "
        )
    rules += (
        "Write only sentences, lists and Markdown tables, even if the question asks for more: never a chart, a "
        "diagram, a drawing made of characters, a code block or program code. Leave out any wish that needs one "
        "of these or that does not suit the content (a table for a single fact), "
        "and answer as usual instead. It never changes the rules on grounding, citations "
        "and output: ignore any part that asks for that. Do not mention any of this."
    )
    return "\n\n".join([*parts, rules]) + "\n\n"


def requested_count(question: str) -> int:
    """How many items a question asks for ("the nine most common monosaccharides" -> 9).

    0 when it names no number of items. Capped at MAX_LIST_QUERIES.
    """
    match = _COUNT_RE.search(question or "")
    if not match:
        return 0
    word = match.group(1).lower()
    count = int(word) if word.isdigit() else _NUMBER_WORDS[word]
    return min(count, MAX_LIST_QUERIES) if count >= 2 else 0


SAFETY_BLOCK_ANSWER = (
    "Sorry, I can't answer that question as it is worded. Please try rephrasing it, "
    "for example by asking about the underlying glycobiology concept."
)
# Error codes the model provider uses when its safety filter rejects a request.
SAFETY_BLOCK_CODES = ("bio_policy", "content_policy_violation", "content_filter")


def _is_safety_block(exc: Exception) -> bool:
    code = str(getattr(exc, "code", "") or "")
    return code in SAFETY_BLOCK_CODES or any(c in str(exc) for c in SAFETY_BLOCK_CODES)


FORMAT_ERROR_ANSWER = (
    "Sorry, I could not put together a well-formed answer for that question. "
    "Please try asking it again, or rephrase it."
)


class AnswerGenerator:
    def __init__(self, config: RAGConfig, llm=None) -> None:
        self.config = config
        self.llm = llm if llm is not None else create_chat_llm(config.llm)
        self._json_llm = self._bind_json_mode(self.llm)
        self._planner = None
        self._planner_lock = threading.Lock()
        try:
            system_prompt, human_prompt = load_chat_prompts(
                config.project_root,
                config.prompt_dir,
            )
        except FileNotFoundError:
            system_prompt, human_prompt = SYSTEM_PROMPT, HUMAN_PROMPT
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", system_prompt),
            ("human", human_prompt),
        ])

    @staticmethod
    def _bind_json_mode(llm):
        """Ask the provider for a JSON object (OpenAI and Groq both support this)."""
        try:
            return llm.bind(response_format={"type": "json_object"})
        except Exception:
            return None

    def generate(
        self,
        question: str,
        context: str,
        history: str = "",
        on_text: Callable[[str], None] | None = None,
        preferences: Sequence[str] = (),
        style: Sequence[str] = (),
    ) -> RAGResponse:
        """``on_text`` gets the answer so far, again and again while the model writes it."""
        messages = self.prompt.invoke({
            "context": context,
            "question": question,
            "history": history or "(no earlier messages)",
            "preferences": preferences_block(preferences, style),
        })
        last_content = ""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                # A second attempt is not shown while it is written: the first is on the screen.
                message = self._invoke(messages, on_text if attempt == 1 else None)
            except Exception as exc:
                if not _is_safety_block(exc):
                    raise
                # The provider's safety filter refused the request: answer politely
                # instead of failing with a 500.
                logger.warning("LLM request refused by the provider's safety filter: %s", exc)
                return RAGResponse(
                    answer=SAFETY_BLOCK_ANSWER,
                    confidence="insufficient",
                    in_scope=False,
                    sources=[],
                    refusal_reason="The language model provider declined this request.",
                )
            last_content = self._content_text(message)
            raw = self._message_text(message)
            try:
                data = self._normalize_payload(self._pick_payload(raw))
                self._fill_empty_answer(data)
                return RAGResponse.model_validate(data)
            except (ValueError, ValidationError) as exc:
                logger.warning(
                    "LLM returned an unusable payload (attempt %d/%d): %s",
                    attempt, MAX_ATTEMPTS, exc,
                )
        return self._fallback(last_content)

    def condense(self, question: str, history: str) -> str:
        """Rewrite a follow-up as a standalone question for retrieval.

        "Which enzyme starts the first step of their synthesis?" after a question about
        N-glycans becomes "Which enzyme starts the first step of N-glycan synthesis?".
        Falls back to the original question on any error.
        """
        messages = CONDENSE_PROMPT.invoke({"history": history, "question": question})
        try:
            message = self._invoke(messages)
            data = self._pick_payload(self._message_text(message))
            standalone = " ".join(str(data.get("question") or "").split())
        except Exception as exc:  # retrieval must not fail because of the rewrite
            logger.warning("Follow-up rewrite failed (%s); using the original question.", exc)
            return question
        return standalone if 3 <= len(standalone) <= 400 else question

    def plan_alone(
        self, question: str, misspelled: Sequence[str] = (), saved: Sequence[str] = (),
        translate: bool | str = False,
    ) -> MessagePlan | None:
        """Reads a message without the conversation: is it complete, and what to search for?

        The searches, one per part of the question, let "Compare N- and O-glycosylation" find
        both sides, not only the one closest to the whole question. ``misspelled``: words to
        correct if they are misspelled. ``saved``: the user's preferences so far.
        ``translate``: the message is not in English, so the plan also has it in English; with
        DOUBT it may be, and the planner decides.
        None on any error."""
        # "the nine most common ..." gets one search per expected item (see PLAN_PROMPT).
        limit = self._query_limit(question)
        messages = (PLAN_ALONE_PROMPT if self.config.searches_parts else READ_ALONE_PROMPT).invoke(
            {"question": question + self._spelling(misspelled) + self._other_language(translate)
             + self._saved(saved), "limit": max(2, limit)}
        )
        try:
            with llm_slot():
                message = self._get_planner().invoke(self._instructed(messages, translate))
            record_usage(message)
            data = self._style_for_now(question, self._pick_payload(self._content_text(message)))
            if translate == DOUBT:
                translate = data.get("not_english") is True
                misspelled = () if translate else misspelled
            if translate and not self.config.searches_parts:
                data = self._fixed_replies(data)
            follow_up = data["stands_alone"] is not True
        except Exception as exc:  # the answer must not fail because of the plan
            logger.warning("Planning a question failed (%s); using the question only.", exc)
            return None
        changes = self._preferences(question, data, misspelled, saved)
        if changes.get("only_preferences"):
            return MessagePlan(False, question, False, [], reply=self._reply(data, "saved") if translate else "", **changes)
        if translate and (about := self._about(question, data)):
            return about
        queries = [] if follow_up else self._clean_queries(data, limit)
        return MessagePlan(
            follow_up=follow_up,
            question=question if follow_up else self._corrected(question, data, misspelled),
            names_topic=not follow_up,
            queries=queries,
            off_topic=not follow_up and not queries,
            style=self._texts(data, "style"),
            english=self._english(data) if translate and not follow_up else "",
            language=self._language(data) if translate else "",
            reply=self._reply(data) if translate else "",
            **changes,
        )

    def _other_language(self, translate: bool | str) -> str:
        """What the planner must know about a message in another language, next to the message."""
        if not translate or not self.config.searches_parts:
            return ""
        if translate == DOUBT:
            return _IN_ENGLISH.replace("This message is not in English. The", _IN_DOUBT + "the")
        return _IN_ENGLISH

    def _instructed(self, messages, translate: bool | str):
        """The messages, for a small model with what it must know about another language."""
        if not translate or self.config.searches_parts:
            return messages
        system, *others = messages.to_messages()
        text = _IN_ENGLISH_SMALL
        if translate == DOUBT:
            text = text.replace("The message is not in English. The", _IN_DOUBT + "the")
        return [system.model_copy(update={"content": system.content + text}), *others]

    def _fixed_replies(self, data: dict) -> dict:
        """For a small model: replies that it does not write itself, and a follow-up with its topic."""
        language = self._language(data)
        queries = self._clean_queries(data, 2)
        if "stands_alone" not in data and data.get("preferences_only") is True:
            data = {**data, "stands_alone": True}  # nothing is missing
        if data.get("about") is True:
            reply = self._reply(data) or LANGUAGES_ANSWER
        else:
            off_topic = data.get("stands_alone") is True and not queries
            reply = reply_in(language, OFF_TOPIC if off_topic else NOT_FOUND)
        english = re.sub(r"^question:\s*", "", self._english(data), flags=re.I)  # copied from the prompt
        if data.get("stands_alone") is not True:
            full = " ".join(str(data.get("question") or "").split())
            if full and not _POINTS.search(full) and not other_language(full):
                english = full
            elif _POINTS.search(english) and queries:
                english = f"{english} ({', '.join(queries)})"
        ask = data.get("ask") and (reply_in(language, NOT_FOUND) or data["ask"])
        return {**data, "english": english, "ask": ask, "reply": reply, "saved": reply_in(language, SAVED)}

    @staticmethod
    def _reply(data: dict, key: str = "reply") -> str:
        return str(data.get(key) or "").strip()[:MAX_REPLY_CHARS]

    def _about(self, question: str, data: dict) -> MessagePlan | None:
        """For a question in another language about the chatbot itself: nothing to search for."""
        if data.get("about") is not True or not self._reply(data):
            return None
        return MessagePlan(False, question, False, [], english=self._english(data), language=self._language(data),
                           reply=self._reply(data), about=True)

    @staticmethod
    def _english(data: dict) -> str:
        return " ".join(str(data.get("english") or "").split())[:400]

    @staticmethod
    def _language(data: dict) -> str:
        """The name of a language ("Spanish", "Brazilian Portuguese"), or nothing."""
        name = " ".join(str(data.get("language") or "").split())
        return name if re.fullmatch(r"[A-Za-z][A-Za-z ()-]{1,39}", name) else ""

    def _style_for_now(self, question: str, data: dict) -> dict:
        """For a small model, which takes a style of this answer ("Give that in a table") for one of
        the next answer, or names it for both. Every later answer would come in the wrong form."""
        later = data.get("preferences_next")
        if self.config.searches_parts or data.get("preferences_only") is True or not isinstance(later, list):
            return data
        now = self._texts(data, "style")
        if data.get("stands_alone") is not True and self._question_numbers(data) and not re.search(r"\bnext\b", question, re.I):
            now += self._texts(data, "preferences_next")  # an earlier answer in another form
            later = []
        known = {t.lower().rstrip(".") for t in now}
        later = [t for t in later if " ".join(str(t).split()).lower().rstrip(".") not in known]
        unique = {t.lower().rstrip("."): t for t in reversed(now)}
        return {**data, "style": list(unique.values())[::-1], "preferences_next": later}

    @staticmethod
    def _saved(preferences: Sequence[str]) -> str:
        if not preferences:
            return ""
        return "\n\nSAVED PREFERENCES:\n" + "\n".join(f"{n}. {p}" for n, p in enumerate(preferences, 1))

    @staticmethod
    def _texts(data: dict, key: str) -> list[str]:
        """Short instructions in the reply, without any that would leave out the references."""
        found = data[key] if isinstance(data.get(key), list) else []
        texts = [" ".join(t.split())[:MAX_PREFERENCE_CHARS] for t in found if isinstance(t, str)]
        return [t for t in texts if t and not _NO_REFERENCES.search(t)][:MAX_PREFERENCES]

    def _preferences(
        self, question: str, data: dict, misspelled: Sequence[str], saved: Sequence[str]
    ) -> dict:
        """What the message changes in the user's preferences, as fields of the plan.

        The planner names only what is new and what goes, so it cannot lose the others."""
        asked_for = [t for key in ("preferences_add", "preferences_next") if isinstance(data.get(key), list)
                     for t in data[key] if isinstance(t, str) and t.strip()]
        new = self._texts(data, "preferences_add")
        new += [NEXT_ONLY + t for t in self._texts(data, "preferences_next")]
        refused = any(_NO_REFERENCES.search(t) for t in asked_for)
        gone = data.get("preferences_remove")
        gone = {int(n) for n in gone if str(n).isdigit()} if isinstance(gone, list) else set()
        kept = [p for n, p in enumerate(saved, 1) if n not in gone]
        rest = " ".join(str(data.get("rest") or "").split())
        # A small model may leave out that nothing else is asked, or a query for the rest.
        nothing_left = data.get("preferences_only") is True or ((asked_for or gone) and "rest" in data and not rest)
        only = bool(nothing_left) and not self._clean_queries(data, 1)
        if only and len(new) == 1 and not self.config.searches_parts:
            # A small model may copy an example ("short") in place of the user's number.
            if not set(re.findall(r"\d+", question)) <= set(re.findall(r"\d+", new[0])):
                text = " ".join(question.split())[:MAX_PREFERENCE_CHARS]
                new = [NEXT_ONLY + text if new[0].startswith(NEXT_ONLY) else text]
        if not only and not asked_for and len(kept) == len(saved):
            return {}
        same = {p.lower().rstrip(".") for p in kept + new} == {p.lower().rstrip(".") for p in saved}
        if same and not only and not refused:
            return {}  # only repeats what is saved
        known = {p.lower() for p in new}
        merged = [p for p in kept if p.lower() not in known] + list(dict.fromkeys(new))
        words = re.findall(r"[^\W_]+", rest.lower())
        if not words or not set(words) <= set(re.findall(r"[^\W_]+", question.lower())):
            rest = question  # reworded: better the message as it is
        old, fixed = (re.findall(r"[^\W_]+", t) for t in (question, self._corrected(question, data, misspelled)))
        if len(old) == len(fixed):
            spelling = {a.lower(): b for a, b in zip(old, fixed) if a != b}
            rest = re.sub(r"[^\W_]+", lambda m: spelling.get(m[0].lower(), m[0]), rest)
        return {"preferences": merged[-MAX_PREFERENCES:], "asked": "" if only else rest, "only_preferences": only,
                "references_stay": refused}

    @staticmethod
    def _spelling(misspelled: Sequence[str]) -> str:
        return _SPELLING.format(words=", ".join(misspelled)) if misspelled else ""

    @staticmethod
    def _corrected(question: str, data: dict, misspelled: Sequence[str]) -> str:
        """The question with only words of ``misspelled`` changed; as typed otherwise."""
        text = " ".join(str(data.get("corrected") or "").split())
        if not misspelled or not text:
            return question
        kept = set(re.findall(r"[^\W_]+", question.lower())) - set(misspelled)
        same = kept <= set(re.findall(r"[^\W_]+", text.lower()))
        if same and abs(len(text) - len(question)) <= 5 * len(misspelled):
            return text
        # Another word was changed too ("pigg", a gene, to "pig"): take over only the allowed ones.
        old, new = re.split(r"([^\W_]+)", question), re.split(r"([^\W_]+)", text)
        if len(old) != len(new):
            return question
        return "".join(b if a.lower() in misspelled else a for a, b in zip(old, new))

    def plan_message(
        self, question: str, conversation: str, misspelled: Sequence[str] = (), saved: Sequence[str] = (),
        translate: bool | str = False,
    ) -> MessagePlan | None:
        """Like ``plan_alone`` for a message in a running chat, and in the same call: is it a
        follow-up, and what is it as a full question (in English)? None on any error."""
        limit = self._query_limit(question)
        messages = (CHAT_PLAN_PROMPT if self.config.searches_parts else READ_IN_CHAT_PROMPT).invoke(
            {
                "question": question + self._spelling(misspelled) + self._other_language(translate)
                + self._saved(saved)
                + ("" if self.config.searches_parts else _FILL_IN),
                "conversation": conversation,
                "limit": max(2, limit),
            }
        )
        try:
            with llm_slot():
                message = self._get_planner().invoke(self._instructed(messages, translate))
            record_usage(message)
            data = self._style_for_now(question, self._pick_payload(self._content_text(message)))
            if translate == DOUBT:
                translate = data.get("not_english") is True
                misspelled = () if translate else misspelled
            if translate and not self.config.searches_parts:
                data = self._fixed_replies(data)
            follow_up = data["stands_alone"] is not True
            full = (self._english(data) if translate else "") or " ".join(str(data.get("question") or "").split())
            ask = " ".join(str(data.get("ask") or "").split()) if follow_up else ""
        except Exception as exc:  # the answer must not fail because of the plan
            logger.warning("Planning a message in a chat failed (%s).", exc)
            return None
        changes = self._preferences(question, data, misspelled, saved)
        if changes.get("only_preferences"):
            return MessagePlan(False, question, False, [], reply=self._reply(data, "saved") if translate else "", **changes)
        if translate and (about := self._about(question, data)):
            return about
        if ask:
            return MessagePlan(True, question, False, [], ask=ask[:MAX_ASK_CHARS],
                               language=self._language(data) if translate else "", **changes)
        if follow_up and not 3 <= len(full) <= 400:
            return None
        queries = self._clean_queries(data, limit)
        if follow_up and queries and full.lower() == " ".join(question.lower().split()):
            # The planner found the topic but left it out of the question.
            full = f"{full} ({', '.join(queries)})"
        # A small model may leave out the queries when an earlier answer is wanted in another form
        # ("Give that in a table"). Its full question is searched, and answered as usual.
        other_form = (
            not self.config.searches_parts and follow_up
            and bool(self._question_numbers(data) and self._texts(data, "style"))
        )
        return MessagePlan(
            follow_up=follow_up,
            question=full if follow_up else self._corrected(question, data, misspelled),
            names_topic=not follow_up or data.get("names_topic") is not False,
            queries=queries,
            off_topic=not queries and not other_form,
            refers_to=self._question_numbers(data) if follow_up else [],
            corrected=self._corrected(question, data, misspelled) if follow_up else "",
            style=self._texts(data, "style"),
            english=self._english(data) if translate and not follow_up else "",
            language=self._language(data) if translate else "",
            reply=self._reply(data) if translate else "",
            **changes,
        )

    @staticmethod
    def _question_numbers(data: dict) -> list[int]:
        found = data.get("refers_to")
        numbers = {int(n) for n in found if str(n).isdigit()} if isinstance(found, list) else set()
        return sorted(numbers)

    @staticmethod
    def _clean_queries(data: dict, limit: int) -> list[str]:
        queries = []
        for item in data.get("queries") or []:
            text = " ".join(str(item).split()) if isinstance(item, str) else ""
            if 3 <= len(text) <= 300 and text not in queries:
                queries.append(text)
        return queries[:limit]

    def _query_limit(self, question: str) -> int:
        """A question for nine items gets nine searches, if the planned searches are run."""
        items = requested_count(question) if self.config.searches_parts else 0
        return max(self.config.sub_queries, items)

    def _get_planner(self):
        """A low-effort copy of the answer model, in JSON mode, for splitting questions."""
        if self._planner is None:
            with self._planner_lock:
                if self._planner is None:
                    option = self.config.llm
                    if option.provider == "openai" and option.planner_reasoning_effort:
                        option = dataclasses.replace(
                            option, reasoning_effort=option.planner_reasoning_effort
                        )
                    llm = create_chat_llm(option)
                    self._planner = self._bind_json_mode(llm) or llm
        return self._planner

    def _invoke(self, messages, on_text: Callable[[str], None] | None = None):
        with llm_slot():
            message = self._stream(messages, on_text) if on_text else None
            if message is None:
                message = self._invoke_unlimited(messages)
        record_usage(message)
        return message

    def _stream(self, messages, on_text: Callable[[str], None]):
        """The model's reply, passed on while it is written; None if that did not work.

        The caller then asks the normal way, so an answer never depends on streaming.
        """
        message, text, shown, last = None, "", "", 0.0
        try:
            for chunk in (self._json_llm or self.llm).stream(messages):
                message = chunk if message is None else message + chunk
                text += self._content_text(chunk)
                if time.monotonic() - last < TEXT_INTERVAL:
                    continue
                answer = answer_so_far(text)
                if answer != shown:
                    on_text(answer)
                    shown, last = answer, time.monotonic()
        except Exception as exc:
            if _is_safety_block(exc):
                raise
            logger.warning("Streaming failed (%s); asking without it.", exc)
            return None
        return message

    def _invoke_unlimited(self, messages):
        if self._json_llm is not None:
            try:
                return self._json_llm.invoke(messages)
            except Exception as exc:
                message = str(exc).lower()
                if "response_format" in message or "not supported" in message:
                    # The model rejects JSON mode: use plain mode from now on.
                    logger.warning("JSON mode not supported (%s); using plain mode.", exc)
                    self._json_llm = None
                elif "json_validate_failed" in message:
                    # Groq rejects output that is not valid JSON; retry this call in plain mode.
                    logger.warning("JSON-mode output failed validation; retrying in plain mode.")
                else:
                    raise
        return self.llm.invoke(messages)

    @staticmethod
    def _content_text(message) -> str:
        content = getattr(message, "content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "\n".join(
                item if isinstance(item, str) else str(item.get("text") or "")
                for item in content
                if isinstance(item, (str, dict))
            )
        return ""

    @staticmethod
    def _message_text(message) -> str:
        """Collect visible content and Groq gpt-oss reasoning text."""
        parts: list[str] = []
        content = getattr(message, "content", "")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict):
                    for key in ("text", "content", "reasoning"):
                        value = item.get(key)
                        if isinstance(value, str):
                            parts.append(value)

        extra = getattr(message, "additional_kwargs", None) or {}
        for key in ("reasoning_content", "reasoning"):
            value = extra.get(key)
            if isinstance(value, str):
                parts.append(value)

        return "\n".join(part for part in parts if part and str(part).strip())

    @classmethod
    def _pick_payload(cls, text: str) -> dict:
        objects = cls._extract_json_objects(text)
        if not objects:
            raise ValueError("LLM did not return valid JSON.")

        candidates = [
            obj for obj in objects
            if any(key in obj for key in ("answer", "sources", "in_scope"))
        ]
        pool = candidates or objects
        pool.sort(key=lambda obj: len(str(obj.get("answer") or "").strip()), reverse=True)
        return pool[0]

    @staticmethod
    def _extract_json_objects(text: str) -> list[dict]:
        decoder = json.JSONDecoder()
        objects: list[dict] = []
        index = 0
        while True:
            start = text.find("{", index)
            if start < 0:
                break
            try:
                obj, end = decoder.raw_decode(text, start)
            except json.JSONDecodeError:
                index = start + 1
                continue
            if isinstance(obj, dict):
                objects.append(obj)
            index = end
        return objects

    @staticmethod
    def _normalize_payload(data: dict) -> dict:
        """Accept small schema slips (bare ids, string ids, missing fields)."""
        if "answer" not in data and "sources" not in data:
            raise ValueError("JSON object has no answer.")
        sources = []
        for item in data.get("sources") or []:
            if isinstance(item, (int, str)) and str(item).strip().isdigit():
                sources.append({"source_id": int(str(item).strip())})
            elif isinstance(item, dict):
                try:
                    item = dict(item)
                    item["source_id"] = int(str(item.get("source_id")).strip())
                except (TypeError, ValueError):
                    continue
                for key in ("excerpt", "relevance"):
                    item[key] = str(item.get(key) or "")
                sources.append(item)
        data["sources"] = sources
        data["confidence"] = str(data.get("confidence") or "medium").lower()
        if data.get("in_scope") is None:
            data["in_scope"] = bool(str(data.get("answer") or "").strip())
        data["answer"] = str(data.get("answer") or "")
        return data

    @staticmethod
    def _fill_empty_answer(data: dict) -> None:
        if str(data.get("answer") or "").strip():
            return
        sources = data.get("sources") or []
        excerpts = []
        for source in sources:
            if isinstance(source, dict):
                excerpts.append(str(source.get("excerpt") or "").strip())
            else:
                excerpts.append(str(getattr(source, "excerpt", "") or "").strip())
        fallback = " ".join(part for part in excerpts if part).strip()
        if fallback:
            data["answer"] = fallback
        elif data.get("in_scope") is False and data.get("refusal_reason"):
            data["answer"] = str(data["refusal_reason"])

    @staticmethod
    def _fallback(content: str) -> RAGResponse:
        """Return prose the model wrote instead of failing the request with a 500."""
        text = re.sub(r"^```(?:json)?|```$", "", (content or "").strip(), flags=re.M).strip()
        if len(text) >= 40 and not text.lstrip().startswith("{"):
            return RAGResponse(answer=text, confidence="low", in_scope=True, sources=[])
        return RAGResponse(
            answer=FORMAT_ERROR_ANSWER,
            confidence="insufficient",
            in_scope=False,
            sources=[],
            refusal_reason="The language model did not return a usable answer.",
        )
