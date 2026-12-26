import dataclasses
import json
import logging
import re
import threading
import time
from collections.abc import Callable

from langchain_core.prompts import ChatPromptTemplate
from pydantic import ValidationError

from llm.prompts import load_chat_prompts
from llm.pool import llm_slot
from llm.registry import create_chat_llm
from llm.usage import record_usage
from rag.config import RAGConfig
from rag.partial_answer import answer_so_far
from rag.prompts import HUMAN_PROMPT, SYSTEM_PROMPT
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
    ) -> RAGResponse:
        """``on_text`` gets the answer so far, again and again while the model writes it."""
        messages = self.prompt.invoke({
            "context": context,
            "question": question,
            "history": history or "(no earlier messages)",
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

    def plan_queries(self, question: str) -> list[str]:
        """Split ``question`` into search queries, one per part it asks about.

        "Compare N- and O-glycosylation" becomes queries for N-glycan attachment and
        O-glycan attachment, so a search can find both sides, not only the one closest to
        the whole question. Returns [] when turned off or on any error.
        """
        limit = self.config.sub_queries
        if limit <= 0:
            return []
        # "the nine most common ..." gets one search per expected item (see PLAN_PROMPT).
        limit = max(limit, requested_count(question))
        messages = PLAN_PROMPT.invoke({"question": question, "limit": max(2, limit)})
        try:
            with llm_slot():
                message = self._get_planner().invoke(messages)
            record_usage(message)
            data = self._pick_payload(self._content_text(message))
        except Exception as exc:  # the answer must not fail because of the split
            logger.warning("Sub-question split failed (%s); using the question only.", exc)
            return []
        queries = []
        for item in data.get("queries") or []:
            text = " ".join(str(item).split()) if isinstance(item, str) else ""
            if 3 <= len(text) <= 300 and text not in queries:
                queries.append(text)
        return queries[:limit]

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
