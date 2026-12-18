import logging

from langchain_huggingface import HuggingFaceEmbeddings

from rag.chapter_catalog import load_catalog
from rag.chroma_store import load_vectorstore
from rag.config import RAGConfig
from rag.context_builder import build_context
from rag.gate import RetrievalGate
from rag.generator import AnswerGenerator
from rag.processor import QueryProcessor
from rag.reranker import BGEReranker
from rag.retriever import VectorRetriever
from rag.schemas import RAGResponse, SourceCitation
from rag.source_meta import build_citations, inline_source_ids, link_inline_citations

logger = logging.getLogger(__name__)

NOT_FOUND_ANSWER = (
    "I could not find sufficient information in the textbook to answer this question. "
    "Try naming the specific glycan class, enzyme, organism, or disease you are asking about."
)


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

        self.retriever = VectorRetriever(vectorstore, self.config)
        self.reranker = BGEReranker(self.config)
        self.gate = RetrievalGate(self.config)
        self.generator = AnswerGenerator(self.config)

    def ask(
        self,
        user_query: str,
        routing_text: str | None = None,
        history: str = "",
        question: str | None = None,
        condense: bool = False,
    ) -> RAGResponse:
        """Answer ``question`` (default: ``user_query``).

        ``user_query`` drives retrieval (it may carry the previous question for
        follow-ups); ``history`` is the recent conversation, shown to the model only to
        resolve references such as "it" or "that".
        """
        query = self.query_processor.process(user_query)
        if condense and history and self.config.rewrite_follow_ups:
            standalone = self.generator.condense(question or query, history)
            logger.info("follow-up rewritten: %r -> %r", question or query, standalone)
            query = self.query_processor.process(standalone)
            routing_text = standalone
        # Route on the user's own question first; fall back to the enriched query so that
        # follow-ups ("tell me more about it") inherit the earlier question's chapter.
        routed = self.catalog.match_query(routing_text) if routing_text else []
        if not routed:
            routed = self.catalog.match_query(query)
        candidates = self.retriever.retrieve(query, routed_chapters=routed)
        ranked = self.reranker.rerank(query, candidates, routed_chapters=routed)
        logger.info(
            "query=%r routed=%s ranked=%s",
            query[:120],
            routed,
            [(d.metadata.get("chapter_number"), round(s, 2)) for d, s in ranked],
        )

        if not self.gate.passes(ranked, scores_are_calibrated=self.reranker.gate_applies):
            return RAGResponse(
                answer=NOT_FOUND_ANSWER,
                confidence="insufficient",
                in_scope=False,
                sources=[],
                refusal_reason=(
                    "Retrieval scores were below the confidence threshold or "
                    "no relevant chunks were found."
                ),
            )

        docs = [doc for doc, _ in ranked]
        context = build_context(docs, self.catalog)
        response = self.generator.generate(question or query, context, history)
        response = self._validate(self._with_inline_sources(response), len(docs))
        sources = build_citations(docs, response, self.catalog)
        answer = link_inline_citations(response.answer, docs, self.catalog)
        return response.model_copy(update={"sources": sources, "answer": answer})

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
