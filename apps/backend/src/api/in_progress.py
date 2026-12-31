"""Answers that are being made, so that a page can show them again after a refresh.

An answer is finished and saved also when the page that asked is gone. Until then
``GET /chatbot_api/sessions/messages/{id}`` says so in ``pending``, with the text so far, and the page
asks again until it is done.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

LONGEST = timedelta(minutes=5)  # as long as the pages wait for an answer

Progress = Callable[[str, str], None]


@dataclass
class Answering:
    question: str
    stage: str | None = None
    text: str = ""
    corrected_question: str | None = None

    def follow(self, on_progress: Progress | None) -> Progress | None:
        """``on_progress`` that is remembered here too. None stays None: without streaming the
        model is not asked to stream either."""
        if on_progress is None:
            return None

        def both(kind: str, value: str) -> None:
            setattr(self, kind, value)  # "stage", "text" or "corrected_question"
            on_progress(kind, value)

        return both


_lock = threading.Lock()
_running: dict[str, list[Answering]] = {}  # by chat; two pages can ask in the same one


@contextmanager
def answering(session_id: str, question: str) -> Iterator[Answering]:
    """Leave it only after the answer is saved."""
    entry = Answering(question)
    with _lock:
        _running.setdefault(session_id, []).append(entry)
    try:
        yield entry
    finally:
        with _lock:
            _running[session_id].remove(entry)
            if not _running[session_id]:
                del _running[session_id]


def current(session_id: str) -> Answering | None:
    with _lock:
        return next(reversed(_running.get(session_id, [])), None)


def perhaps_elsewhere(messages: list) -> Answering | None:
    """With BACKEND_WORKERS > 1 another process may be at work: a recent question without an answer."""
    if os.getenv("BACKEND_WORKERS", "1").strip() in ("", "1") or not messages:
        return None
    last = messages[-1]
    if last.role != "user":
        return None
    asked = datetime.fromisoformat(last.created_at)
    if asked.tzinfo is None:
        asked = asked.replace(tzinfo=timezone.utc)
    return Answering(last.content) if datetime.now(timezone.utc) - asked < LONGEST else None
