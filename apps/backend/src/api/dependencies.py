import logging
import threading
from functools import lru_cache

from rag.pipeline import RAGPipeline
from session.store import SessionStore


logger = logging.getLogger("api")
_rag: RAGPipeline | None = None
_rag_lock = threading.Lock()


def get_rag_pipeline() -> RAGPipeline:
    """The search with its models, loaded once; a question that comes while they load waits here."""
    global _rag
    if _rag is None:
        with _rag_lock:
            if _rag is None:
                pipeline = RAGPipeline()
                pipeline.warm_up()
                _rag = pipeline
    return _rag


def load_rag_in_background() -> threading.Thread:
    """At the start of the API, so that the first question does not wait for the models."""

    def load() -> None:
        try:
            get_rag_pipeline()
            logger.info("Search models loaded")
        except Exception:  # for example no book yet: the first question tries again
            logger.warning("Search models not loaded at the start; the first question loads them", exc_info=True)

    thread = threading.Thread(target=load, name="load-models", daemon=True)
    thread.start()
    return thread


@lru_cache
def get_session_store() -> SessionStore:
    return SessionStore()
