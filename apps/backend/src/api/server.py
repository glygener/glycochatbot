import logging
import os

import anyio.to_thread
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.answer_stream import BUSY, FAILED
from api.auth import auth_secret, interface_token
from api.dependencies import load_rag_in_background
from api.log_file import FORMAT, start_log_file
from api.routes import auth, chat, health, sessions, status
from api.visitor import VisitorIP
from llm.pool import LLMBusy
from session.db import PoolTimeout, get_pool, init_db

logging.basicConfig(level=logging.INFO, format=FORMAT)
start_log_file()
logger = logging.getLogger("api")

API_PATH = "/chatbot_api"

app = FastAPI(
    title="GlyGen Chatbot API",
    description="RAG chatbot for Essentials of Glycobiology, Fourth Edition, with session memory.",
    version="0.3.0",
)


def _api_threads() -> int:
    try:
        return max(1, int(os.getenv("API_THREADS", "100")))
    except ValueError:
        return 100


@app.on_event("startup")
async def startup() -> None:
    # Synchronous endpoints run in this thread pool (default 40). A chat request holds its
    # thread while it waits for the LLM, so a bigger pool keeps quick requests (sign-in,
    # chat list) from queueing behind slow answers. CPU-heavy search is capped separately
    # (RAG_CPU_SLOTS) and database connections by DATABASE_POOL_SIZE.
    anyio.to_thread.current_default_thread_limiter().total_tokens = _api_threads()
    auth_secret()  # does not start with a missing or public one
    if not interface_token():
        logger.warning("INTERFACE_TOKEN is not set: programs can call the API without the page.")
    await anyio.to_thread.run_sync(init_db)
    logger.info(
        "request threads=%d, database pool size=%d",
        _api_threads(),
        get_pool().max_size,
    )
    load_rag_in_background()


@app.on_event("shutdown")
def shutdown() -> None:
    get_pool().close_all()


@app.exception_handler(PoolTimeout)
@app.exception_handler(LLMBusy)
async def pool_timeout(request: Request, exc: Exception) -> JSONResponse:
    logger.warning("%s on %s %s", exc, request.method, request.url.path)
    return JSONResponse(
        status_code=503,
        content={"detail": BUSY},
        headers={"Retry-After": "5"},
    )


def _names_field(error: dict) -> str:
    """What is wrong with one field of a request, for the visitor: "Username needs to have ..."."""
    if not isinstance(error["loc"][-1], str) or len(error["loc"]) < 2:
        return error["msg"]  # about the whole request
    field = error["loc"][-1].replace("_", " ").capitalize()
    limits = error.get("ctx") or {}
    if error["type"] in ("string_too_short", "string_too_long"):
        short = error["type"] == "string_too_short"
        count = limits["min_length" if short else "max_length"]
        return f"{field} needs to have at {'least' if short else 'most'} {count} character{'' if count == 1 else 's'}."
    if error["type"] == "missing":
        return f"{field} is required."
    if error["type"] == "string_type":
        return f"{field} needs to be text."
    return f"{field}: {error['msg']}"


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """As FastAPI's own reply, but ``msg``, which both interfaces show, names the field."""
    errors = [{**error, "msg": _names_field(error)} for error in jsonable_encoder(exc.errors())]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
    # Log the full traceback (in the server log) instead of a bare 500.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": FAILED})


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "GlyGen Chatbot API",
        "health": "/health",
        "docs": "/docs",
        "ui": "http://127.0.0.1:8501",
    }

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(VisitorIP)  # added last, so it runs first

app.include_router(health.router)
app.include_router(status.router)
for part in (auth, sessions, chat):
    app.include_router(part.router, prefix=API_PATH)


def main() -> None:
    import uvicorn

    uvicorn.run(
        "api.server:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
    )


if __name__ == "__main__":
    main()
