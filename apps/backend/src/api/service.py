from functools import lru_cache

from api.dependencies import get_session_store
from api.orchestrator import ChatOrchestrator


@lru_cache
def get_orchestrator() -> ChatOrchestrator:
    # Does not wait for the RAG models, which are loaded in the background (see server.py).
    return ChatOrchestrator(get_session_store())
