import logging
from collections.abc import Callable

from langchain_chroma import Chroma
from langchain_core.documents import Document

from rag.config import RAGConfig
from rag.words import WordIndex, best_uses

logger = logging.getLogger(__name__)

WORD_PASSAGES = 3  # candidates added for each rare word the search missed
MAX_MISSED_WORDS = 4


class VectorRetriever:
    """Dense retrieval plus chapter routing.

    Plain similarity search over 1000-character chunks often misses the chapter a question
    is about (issues #45/#46: "what are N-glycans?" returned Chapters 1, 3 and 6, never
    Chapter 9). When the question names a chapter topic, the best chunks from that
    chapter are fetched with a metadata filter and placed ahead of the general results.
    Rare words that none of the results contain are looked up exactly (see rag/words.py).
    """

    def __init__(self, vectorstore: Chroma, config: RAGConfig, book_name: str,
                 word_index: Callable[[], WordIndex] = WordIndex) -> None:
        self.vectorstore = vectorstore
        self.config = config
        self.book_name = book_name  # the book whose chapters a question is routed to
        self._word_index = word_index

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
                        filter={"$and": [
                            {"chapter_number": number}, {"book_name": self.book_name},
                        ]},
                    )
                )
            except Exception:  # a filter error must never break the answer
                logger.exception("Chapter-filtered search failed for chapter %s", number)

        found = routed + general
        return _dedupe(found + self._missed_words(query, found))

    def _missed_words(self, query: str, found: list[Document]) -> list[Document]:
        try:
            missing = self._word_index().missing(query, [doc.page_content for doc in found])
            added: list[Document] = []
            # Rarest first: the rarer the word, the more it says about the question.
            for word, ids in sorted(missing.items(), key=lambda item: len(item[1]))[:MAX_MISSED_WORDS]:
                rows = self.vectorstore.get(ids=ids, include=["documents", "metadatas"])
                docs = [
                    Document(page_content=text, metadata=meta or {})
                    for text, meta in zip(rows["documents"], rows["metadatas"])
                    # Study questions repeat the words of a question without answering it.
                    if (meta or {}).get("section") != "study_guide"
                ]
                added += [docs[i] for i in best_uses(word, [d.page_content for d in docs], WORD_PASSAGES)]
            return added
        except Exception:  # an extra lookup must never break the answer
            logger.exception("Exact-word lookup failed")
            return []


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
