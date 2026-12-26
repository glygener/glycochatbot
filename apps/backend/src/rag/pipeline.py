import logging
import os
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings

from rag.chapter_catalog import load_catalog
from rag.chroma_store import load_vectorstore
from rag.config import RAGConfig
from rag.context_builder import build_context, source_name
from rag.gate import RetrievalGate
from rag.generator import AnswerGenerator, requested_count
from rag.hyphens import HyphenRestorer
from rag.overlap import keep_rest, trim_overlaps
from rag.partial_answer import close_emphasis, readable
from rag.processor import QueryProcessor
from rag.reranker import BGEReranker
from rag.retriever import VectorRetriever
from rag.schemas import RAGResponse, SourceCitation
from rag.source_meta import build_citations, inline_source_ids, link_inline_citations, number_sources
from rag.stage_timer import StageTimer
from rag.whole_sentences import complete_sentences

logger = logging.getLogger(__name__)

NOT_FOUND_ANSWER = (
    "I could not find sufficient information in my sources to answer this question. "
    "Try naming the specific glycan class, enzyme, organism, or disease you are asking about."
)


EARLY_CHECK = 4  # passages scored first, to start planning before the others are scored
LIST_ITEM_CANDIDATES = 5  # candidates per item search for "list N items" questions


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, default)))
    except ValueError:
        return default


def _vocabulary(embeddings) -> frozenset[str]:
    """Whole words the embedding model has an entry for."""
    try:
        return frozenset(embeddings._client.tokenizer.get_vocab())
    except Exception:  # only limits the exact-word lookup, so never stop the app
        logger.exception("Could not read the embedding model's vocabulary")
        return frozenset()


class RAGPipeline:
    def __init__(self, config: RAGConfig | None = None) -> None:
        self.config = config or RAGConfig.from_env()
        self.query_processor = QueryProcessor()
        self.catalog = load_catalog(str(self.config.project_root))

        # Retrieval embeddings always use MiniLM from ingest settings, not LLM_OPTION.
        # HF_TOKEN is already in the environment from RAGConfig.from_env().
        embeddings = HuggingFaceEmbeddings(
            model_name=self.config.embedding_model,
            encode_kwargs={"normalize_embeddings": True},
        )
        vectorstore = load_vectorstore(self.config, embeddings)

        self.hyphens = HyphenRestorer(vectorstore, _vocabulary(embeddings))
        self.retriever = VectorRetriever(
            vectorstore, self.config, self.catalog.book_name, lambda: self.hyphens.words
        )
        self.reranker = BGEReranker(self.config)
        self.gate = RetrievalGate(self.config)
        self.generator = AnswerGenerator(self.config)
        # Runs the sub-question searches in parallel (several per question, for all users).
        self._executor = ThreadPoolExecutor(
            max_workers=_env_int("RAG_SEARCH_THREADS", 16), thread_name_prefix="search"
        )
        # Splits questions into parts while the first search runs; as many as may call the LLM.
        self._planners = ThreadPoolExecutor(
            max_workers=_env_int("LLM_MAX_CONCURRENCY", 32), thread_name_prefix="planner"
        )
        # Embedding + reranking use every CPU core for one question, so running many at
        # once only makes each slower (measured: ~5 questions/s on 16 cores whether 4 or
        # 32 run together). Questions beyond RAG_CPU_SLOTS wait their turn here, in order,
        # instead of slowing everyone down.
        self._cpu_slots = threading.BoundedSemaphore(_env_int("RAG_CPU_SLOTS", 4))

    def ask(
        self,
        user_query: str,
        routing_text: str | None = None,
        history: str = "",
        question: str | None = None,
        condense: bool = False,
        on_progress: Callable[[str, str], None] | None = None,
    ) -> RAGResponse:
        """Answer ``question`` (default: ``user_query``).

        ``user_query`` drives retrieval (it may carry the previous question for
        follow-ups); ``history`` is the recent conversation, shown to the model only to
        resolve references such as "it" or "that".

        ``on_progress`` gets ("stage", "searching"), then ("stage", "preparing"), then
        ("text", answer so far) again and again while the answer is written, with the same
        references to chapters as the finished one.
        """
        timer = StageTimer()
        if on_progress:
            on_progress("stage", "searching")
        # Hyphens lost in copy and paste ("Nglycan") are put back for the search, the
        # planner and the model; the saved chat keeps what the user typed.
        user_query = self.hyphens.restore(user_query)
        routing_text = self.hyphens.restore(routing_text) if routing_text else routing_text
        question = self.hyphens.restore(question) if question else question
        query = self.query_processor.process(user_query)
        if condense and history and self.config.rewrite_follow_ups:
            standalone = self.generator.condense(question or query, history)
            logger.info("follow-up rewritten: %r -> %r", question or query, standalone)
            query = self.query_processor.process(standalone)
            routing_text = standalone
            timer.done("follow_up")
        # Route on the user's own question first; fall back to the enriched query so that
        # follow-ups ("tell me more about it") inherit the earlier question's chapter.
        routed = self.catalog.match_query(routing_text) if routing_text else []
        if not routed:
            routed = self.catalog.match_query(query)
        planning = None  # the LLM splits the question while the CPU goes on searching
        plan_text = routing_text if condense and routing_text else (question or query)

        def start_planning():
            # With this request's context: token counting and the visitor's address in the log.
            return self._planners.submit(copy_context().run, self.generator.plan_queries, plan_text)

        scores_known: dict[str, float] = {}
        with self._cpu_slots:
            candidates = self.retriever.retrieve(query, routed_chapters=routed)
            if self.config.sub_queries > 0:
                # One good passage is enough to know that the question will not be refused below,
                # so planning can start. Refused questions never make an LLM call.
                first = self.reranker.score(query, candidates[:EARLY_CHECK], scores_known)
                if self.gate.passes(first, scores_are_calibrated=self.reranker.gate_applies):
                    planning = start_planning()
            ranked = self.reranker.rerank(query, candidates, routed_chapters=routed, known=scores_known)
        timer.done("search")
        logger.info(
            "query=%r routed=%s ranked=%s",
            query[:120],
            routed,
            [(source_name(d), round(s, 2)) for d, s in ranked],
        )

        if not self.gate.passes(ranked, scores_are_calibrated=self.reranker.gate_applies):
            logger.info("refused after %s", timer)
            return RAGResponse(
                answer=NOT_FOUND_ANSWER,
                confidence="insufficient",
                in_scope=False,
                sources=[],
                refusal_reason=(
                    "Retrieval scores were below the confidence threshold or "
                    "no relevant chunks were found."
                ),
                step_seconds=timer.seconds(),
            )

        docs = [doc for doc, _ in ranked]
        main = {id(doc) for doc in docs}
        sub_queries: list[str] = []
        score_of = {id(doc): score for doc, score in ranked}
        if self.config.sub_queries > 0:
            planning = planning or start_planning()
            items = requested_count(plan_text)
            # Does not depend on the parts, so it is done while they are still being planned.
            deeper = [] if items else self._search_deeper(query, routed, scores_known)
            sub_queries = planning.result()
            timer.done("planning")
            if items:
                # One search per expected item: each adds its best new chunk, so every
                # item can bring its own supporting passage.
                # Each item search keeps one chunk, so a few book-wide candidates are
                # enough (fewer passages for the reranker to score).
                extra = self._sub_query_chunks(
                    sub_queries, [], docs, score_of,
                    per_query=1, max_extra=max(self.config.max_extra_chunks, items),
                    candidates=LIST_ITEM_CANDIDATES, replace_seen=False,
                )
            else:
                extra = self._sub_query_chunks(
                    sub_queries, routed, docs, score_of, question_ranked=deeper
                )
            docs = docs + extra
            timer.done("more_search")
        # Text shared by two chunks (chunk overlap, repeated passages) is shown once.
        docs, origin = trim_overlaps(docs)
        score_of = {id(doc): score_of.get(id(origin[id(doc)]), float("-inf")) for doc in docs}
        # Main results come first, so the follow-up ones start after the last of them.
        follow_up_from = sum(id(origin[id(doc)]) in main for doc in docs)
        # Only for the model: scores and citations below go by the passages themselves.
        whole = complete_sentences(docs, self.retriever)
        context = build_context(whole, self.catalog, follow_up_from, sub_queries)

        writing = False

        def show(written: str) -> None:
            nonlocal writing
            if not writing:
                writing = True
                timer.done("first_words")
            text = close_emphasis(link_inline_citations(readable(written), docs, self.catalog))
            on_progress("text", text)

        streaming = {}
        if on_progress:
            on_progress("stage", "preparing")
            streaming = {"on_text": show}
        response = self.generator.generate(question or query, context, history, **streaming)
        timer.done("writing" if writing else "answer")
        logger.info("answered after %s", timer)
        response = self._validate(self._with_inline_sources(response), len(docs))
        scores = [score_of.get(id(doc), float("-inf")) for doc in docs]
        sources = build_citations(
            docs,
            response,
            self.catalog,
            scores=scores if self.reranker.gate_applies else None,
            related_margin=self.config.related_score_margin,
            max_related=self.config.max_related_chapters,
        )
        names = number_sources(response.answer, docs, sources, self.catalog)
        sources = [s.model_copy(update={"label": names.get(s.book_name or "")}) for s in sources]
        answer = link_inline_citations(response.answer, docs, self.catalog, names)
        return response.model_copy(
            update={"sources": sources, "answer": answer, "step_seconds": timer.seconds()}
        )

    def _search_deeper(
        self, question: str, routed: list[int], known: dict[str, float] | None = None
    ) -> list[tuple[Document, float]]:
        """The whole question searched once more with the larger candidate pool, ranked.

        ``known`` has the scores of the first search, whose passages are found again here."""
        if self.config.question_chunks <= 0:
            return []
        try:
            with self._cpu_slots:
                found = self.retriever.retrieve(
                    question, routed_chapters=routed, k=self.config.sub_query_candidates
                )
                return self.reranker.rerank(question, found, routed_chapters=routed, known=known)
        except Exception:  # an extra search must not break the answer
            logger.exception("Second search for the question failed")
            return []

    def _sub_query_chunks(
        self,
        sub_queries: list[str],
        routed: list[int],
        have: list[Document],
        score_of: dict[int, float] | None = None,
        per_query: int | None = None,
        max_extra: int | None = None,
        candidates: int | None = None,
        replace_seen: bool = True,
        question_ranked: list[tuple[Document, float]] | None = None,
    ) -> list[Document]:
        """The best new chunks for each part of the question.

        The main search ranks chunks against the whole question, so for "why" and
        multi-part questions the chunks about one part can all outrank the others. Each
        part is searched on its own and its best ``sub_query_chunks`` chunks not already
        shown are added, at most ``max_extra_chunks`` in all, after the main results.
        The parts take turns, so the limit never leaves the last part out. A chunk that is
        already shown is replaced by the part's next best one, unless ``replace_seen`` is
        off (searches for list items, where one good chunk per item is enough).

        Up to ``question_chunks`` new chunks of ``question_ranked`` (see ``_search_deeper``)
        are added after the others. They come on top of
        ``max_extra_chunks``, so they never take a place from a part of the question.

        ``score_of`` receives the scores of the ``question_ranked`` chunks only. A part is a
        different, shorter query with much higher scores (about 10 against 4), and related
        chapters are chosen by how close they score to the user's question.
        """
        take = per_query or self.config.sub_query_chunks
        cap = max_extra or self.config.max_extra_chunks
        seen = {doc.page_content.strip(): doc for doc in have}
        extra: list[Document] = []
        texts = [self.query_processor.process(q) for q in sub_queries]

        def search(text: str) -> list[Document]:
            try:
                return self.retriever.retrieve(
                    text, routed_chapters=routed, k=candidates or self.config.sub_query_candidates
                )
            except Exception:  # a failed part must not break the answer
                logger.exception("Sub-query search failed for %r", text)
                return []

        # Searches run in parallel; their candidates are reranked in one model call.
        # The slot is held by this request thread only (the searches never take one).
        with self._cpu_slots:
            found = list(self._executor.map(search, texts))
            try:
                ranked_lists = self.reranker.rerank_many(texts, found, routed_chapters=routed)
            except Exception:
                logger.exception("Sub-query reranking failed")
                return []
        queues = [iter(ranked if replace_seen else ranked[:take]) for ranked in ranked_lists]
        for _ in range(take):
            for queue in queues:
                for doc, _ in queue:
                    key = doc.page_content.strip()
                    if key in seen:
                        keep_rest(seen[key], doc)  # text of near-duplicates found here
                        continue
                    seen[key] = doc
                    extra.append(doc)
                    break
        extra = extra[:cap]
        shown = {doc.page_content.strip() for doc in [*have, *extra]}
        deeper: list[Document] = []
        for doc, score in question_ranked or []:
            if len(deeper) >= self.config.question_chunks:
                break
            key = doc.page_content.strip()
            if key in shown:
                continue
            shown.add(key)
            deeper.append(doc)
            if score_of is not None:
                score_of[id(doc)] = score
        logger.info(
            "sub_queries=%s added=%s question_added=%s",
            sub_queries,
            [source_name(d) for d in extra],
            [source_name(d) for d in deeper],
        )
        return extra + deeper

    @staticmethod
    def _with_inline_sources(response: RAGResponse) -> RAGResponse:
        """Make sure every SOURCE cited inline is also listed in ``sources``.

        Otherwise a chapter shown as "(Ch. 10)" in the text could end up under
        "Related chapters" instead of "Sources".
        """
        listed = {s.source_id for s in response.sources}
        extra = [
            SourceCitation(source_id=n, relevance="Cited in the answer.")
            for n in inline_source_ids(response.answer)
            if n not in listed
        ]
        if not extra:
            return response
        return response.model_copy(update={"sources": [*response.sources, *extra]})

    @staticmethod
    def _validate(response: RAGResponse, source_count: int) -> RAGResponse:
        """Drop citations that point outside the context.

        An in-scope answer whose citations are all invalid is kept (the retrieved chapters
        are still listed as related sources) but its confidence is lowered. Previously such
        answers were flipped to out-of-scope while still being shown, which was confusing.
        """
        valid = [s for s in response.sources if 1 <= s.source_id <= source_count]
        update: dict = {"sources": valid}
        if response.in_scope and not valid and response.confidence in ("high", "medium"):
            update["confidence"] = "low"
        return response.model_copy(update=update)
