"""Answers sent while they are written, when ``CHAT_STREAMING`` is on in ``.env``.

``POST /api/v1/chat/stream`` replies with one JSON object per line:

* ``{"type": "stage", "stage": ...}``: ``searching`` (the book) or ``preparing`` (the model has the
  passages and has not written anything yet). Not sent for replies that need no search.
* ``{"type": "searched_question", "searched_question": ...}``: how the question was understood, only
  if that is not as typed (spelling corrected, follow-up completed).
* ``{"type": "text", "text": ...}``: the whole answer so far, ready to show. Not only the new
  words, because earlier text can change: "(Ch. 9)" becomes "(Book 1, Ch. 9)" when the answer
  goes on to cite a second book.
* ``{"type": "done", ...}``: the finished answer, the same as ``POST /api/v1/chat`` returns.
* ``{"type": "error", "status": ..., "detail": ...}``: what ``/chat`` would have failed with.

The model's reasoning is never part of it. Both interfaces ask ``/auth/mode`` whether to use this
or ``/chat``; search, prompt, final text and saved chat are the same for both.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Callable

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool

from llm.pool import LLMBusy
from session.db import PoolTimeout

logger = logging.getLogger("api.stream")

BUSY = "The chatbot is very busy right now. Please try again in a moment."
FAILED = "Internal server error."
NO_ANSWER = "Something went wrong and there is no answer. Please try again in a few minutes."

_running: set[asyncio.Task] = set()  # keeps the tasks alive until they are done


def streaming_on() -> bool:
    """CHAT_STREAMING; off when it is not set."""
    return os.getenv("CHAT_STREAMING", "").strip().lower() in ("1", "true", "yes", "on")


def failure_text(exc: Exception) -> str:
    """What the chat says in place of an answer; both interfaces use the same words."""
    return BUSY if isinstance(exc, (LLMBusy, PoolTimeout)) else NO_ANSWER


def _error(exc: Exception) -> dict:
    if isinstance(exc, HTTPException):
        return {"type": "error", "status": exc.status_code, "detail": exc.detail}
    if isinstance(exc, (LLMBusy, PoolTimeout)):
        logger.warning("%s while streaming an answer", exc)
        return {"type": "error", "status": 503, "detail": BUSY}
    logger.error("Streaming an answer failed", exc_info=exc)
    return {"type": "error", "status": 500, "detail": FAILED}


async def stream_answer(answer: Callable[[Callable[[str, str], None]], dict]) -> AsyncIterator[str]:
    """Runs ``answer(on_progress)`` in a request thread and yields the lines to send.

    It runs to its end also when the visitor closes the page, so the answer is saved and there
    when the chat is opened again, as with ``/chat``.
    """
    loop = asyncio.get_running_loop()
    events: asyncio.Queue[dict] = asyncio.Queue()

    def on_progress(kind: str, value: str) -> None:
        loop.call_soon_threadsafe(events.put_nowait, {"type": kind, kind: value})

    async def run() -> None:
        try:
            result = await run_in_threadpool(answer, on_progress)
            events.put_nowait({"type": "done", **result})
        except Exception as exc:
            events.put_nowait(_error(exc))

    task = asyncio.create_task(run())
    _running.add(task)
    task.add_done_callback(_running.discard)
    while True:
        event = await events.get()
        yield json.dumps(event) + "\n"
        if event["type"] in ("done", "error"):
            return
