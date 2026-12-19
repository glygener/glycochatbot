import logging

from langchain_chroma import Chroma
from langchain_core.documents import Document

from rag.config import RAGConfig

logger = logging.getLogger(__name__)


class VectorRetriever:
    """Dense retrieval plus chapter routing.

    Plain similarity search over 1000-character chunks often misses the chapter a question
    is about (issues #45/#46: "what are N-glycans?" returned Chapters 1, 3 and 6, never
    Chapter 9). When the question names a chapter topic, the best chunks from that
    chapter are fetched with a metadata filter and placed ahead of the general results.
    """

    def __init__(self, vectorstore: Chroma, config: RAGConfig) -> None:
        self.vectorstore = vectorstore
        self.config = config

    def retrieve(
        self,
        query: str,
        routed_chapters: list[int] | None = None,
        k: int | None = None,
    ) -> list[Document]:
        general = self.vectorstore.similarity_search(query, k=k or self.config.top_k_retrieval)

        routed: list[Document] = []
        for number in routed_chapters or []:
            try:
                routed.extend(
                    self.vectorstore.similarity_search(
                        query,
                        k=self.config.top_k_routed,
                        filter={"chapter_number": number},
                    )
                )
            except Exception:  # a filter error must never break the answer
                logger.exception("Chapter-filtered search failed for chapter %s", number)

        return _dedupe(routed + general)


def _dedupe(documents: list[Document]) -> list[Document]:
    seen: set[str] = set()
    unique: list[Document] = []
    for doc in documents:
        key = doc.page_content.strip()
        if key in seen:
            continue
        seen.add(key)
        unique.append(doc)
    return unique
