import logging
import threading

from langchain_core.documents import Document

from rag.config import RAGConfig
from rag.context_builder import is_other_book
from rag.overlap import drop_near_duplicates

logger = logging.getLogger(__name__)

# Strategies that load a cross-encoder. "none" keeps retrieval order.
CROSS_ENCODER_STRATEGIES = {"bge", "cross_encoder", "cross-encoder"}

# Added to the cross-encoder score of chunks from a chapter the question names.
CHAPTER_BOOST = 3.0


class BGEReranker:
    """Cross-encoder reranking with chapter boosting and chapter diversity.

    The model named in config/llms.json -> reranker.model is loaded with the first
    search, at the start of the API. The default is the small ``cross-encoder/ms-marco-MiniLM-L-6-v2`` (~90 MB);
    ``BAAI/bge-reranker-base`` (~1.1 GB) ranks better but exhausted memory on small hosts.
    Set ``ranking_strategy`` to ``"none"`` to skip the model entirely. If the model cannot
    be loaded, retrieval order is kept and the error is logged, so chat keeps working.
    """

    def __init__(self, config: RAGConfig) -> None:
        self.config = config
        self._model = None
        self._load_failed = False
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return (
            self.config.ranking_strategy.lower() in CROSS_ENCODER_STRATEGIES
            and not self._load_failed
        )

    def _get_model(self):
        if self._model is not None or not self.enabled:
            return self._model
        with self._lock:
            if self._model is None and not self._load_failed:
                try:
                    from sentence_transformers import CrossEncoder

                    self._model = CrossEncoder(self.config.reranker_model, max_length=512)
                    logger.info("Loaded reranker %s", self.config.reranker_model)
                except Exception:
                    self._load_failed = True
                    logger.exception(
                        "Could not load reranker %s; keeping retrieval order.",
                        self.config.reranker_model,
                    )
        return self._model

    def rerank(
        self,
        query: str,
        documents: list[Document],
        routed_chapters: list[int] | None = None,
        known: dict[str, float] | None = None,
    ) -> list[tuple[Document, float]]:
        """``known`` keeps the model's scores for ``query`` by passage text, so that a second
        search for the same query scores only the passages that are new to it."""
        if known is None:
            return self.rerank_many([query], [documents], routed_chapters)[0]
        return self._finish(self.score(query, documents, known), routed_chapters)

    def score(
        self, query: str, documents: list[Document], known: dict[str, float]
    ) -> list[tuple[Document, float]]:
        """The documents with their scores, best first, before anything is boosted or left out."""
        model = self._get_model()
        new = list(dict.fromkeys(d.page_content for d in documents if d.page_content not in known))
        if model is not None and new:
            scores = model.predict([(query, text) for text in new], show_progress_bar=False)
            known.update(zip(new, map(float, scores)))
        scores = None if model is None else [known[d.page_content] for d in documents]
        return sorted(self._scored(documents, scores), key=lambda item: item[1], reverse=True)

    def rerank_many(
        self,
        queries: list[str],
        document_lists: list[list[Document]],
        routed_chapters: list[int] | None = None,
    ) -> list[list[tuple[Document, float]]]:
        """Rerank several queries' candidates with one model call (faster on CPU)."""
        model = self._get_model()
        scores: list[float] = []
        if model is not None:
            pairs = [(q, doc.page_content) for q, docs in zip(queries, document_lists) for doc in docs]
            if pairs:
                scores = [float(s) for s in model.predict(pairs, show_progress_bar=False)]
        results, start = [], 0
        for documents in document_lists:
            own = None if model is None else scores[start:start + len(documents)]
            start += len(documents)
            results.append(self._finish(self._scored(documents, own), routed_chapters))
        return results

    @staticmethod
    def _scored(documents: list[Document], scores: list[float] | None) -> list[tuple[Document, float]]:
        if scores is None:
            # No model: keep retrieval order with a rank-based score (always passes the gate).
            return [(doc, -index / 100.0) for index, doc in enumerate(documents)]
        return list(zip(documents, scores))

    def _finish(
        self,
        scored: list[tuple[Document, float]],
        routed_chapters: list[int] | None,
    ) -> list[tuple[Document, float]]:
        if not scored:
            return []
        routed = set(routed_chapters or [])
        if routed:
            scored = [
                (doc, score + (CHAPTER_BOOST if _chapter(doc) in routed else 0.0))
                for doc, score in scored
            ]
        scored.sort(key=lambda item: item[1], reverse=True)
        # A chunk that mostly repeats a better one would waste a slot (rag/overlap.py).
        scored = drop_near_duplicates(scored)
        return _diversify(scored, self.config.top_k_rerank, self.config.max_chunks_per_chapter)

    @property
    def gate_applies(self) -> bool:
        """The score threshold is only meaningful for real cross-encoder scores."""
        return self._model is not None


def _chapter(doc: Document):
    """The main textbook's chapter number, or None."""
    if is_other_book(doc):
        return None
    value = doc.metadata.get("chapter_number")
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _group(doc: Document):
    """What the per-chapter limit counts: a chapter of any book, or a whole paper."""
    if is_other_book(doc):
        meta = doc.metadata
        return meta.get("book_name"), meta.get("chapter_number"), meta.get("chapter_name")
    return _chapter(doc)


def _diversify(
    scored: list[tuple[Document, float]],
    limit: int,
    max_per_chapter: int,
) -> list[tuple[Document, float]]:
    """Take the best chunks, at most ``max_per_chapter`` from any one chapter.

    Without a cap the top 5 chunks can all come from one long chapter, which hides other
    relevant chapters from both the answer and the source list.
    """
    if max_per_chapter <= 0:
        return scored[:limit]
    picked: list[tuple[Document, float]] = []
    overflow: list[tuple[Document, float]] = []
    counts: dict[object, int] = {}
    for doc, score in scored:
        key = _group(doc)
        if key is not None and counts.get(key, 0) >= max_per_chapter:
            overflow.append((doc, score))
            continue
        counts[key] = counts.get(key, 0) + 1
        picked.append((doc, score))
        if len(picked) >= limit:
            return picked
    return (picked + overflow)[:limit]
