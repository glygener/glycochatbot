from fastapi import APIRouter

from api.schemas import HealthResponse
from glyco_chroma.settings import ChromaSettings
from glyco_chroma.store import chroma_is_ready
from rag.config import RAGConfig
from session.db import connect, init_db

router = APIRouter(tags=["health"])


def _database_ready() -> bool:
    try:
        init_db()
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
        return True
    except Exception:
        return False


def _chroma_ready() -> bool:
    try:
        try:
            config = RAGConfig.from_env()
            collection_name = config.collection_name
            chroma_dir = config.chroma_dir
        except Exception:
            collection_name = "glyco_corpus"
            chroma_dir = None

        chroma_settings = ChromaSettings.from_env(
            collection_name=collection_name,
            chroma_dir=chroma_dir,
        )
        return chroma_is_ready(chroma_settings)
    except Exception:
        return False


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness + dependency flags. Always returns 200 so Docker healthchecks
    do not fail on a raised config/Chroma error; use the boolean fields for readiness.
    """
    try:
        database_ready = _database_ready()
        chroma_ready = _chroma_ready()
        status = "ok" if database_ready and chroma_ready else "degraded"
        return HealthResponse(
            status=status,
            chroma_ready=chroma_ready,
            database_ready=database_ready,
        )
    except Exception:
        return HealthResponse(
            status="degraded",
            chroma_ready=False,
            database_ready=False,
        )
