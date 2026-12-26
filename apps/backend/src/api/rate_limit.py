"""How many requests a visitor may make in a minute, so that a program cannot use up the LLM credit.

* ``RATE_LIMIT_VISITOR`` (default 10): questions per username, or per browser without sign-in.
* ``RATE_LIMIT_ADDRESS`` (default 60): questions per network address, because a program can make up
  a new browser id for each question; and as many sign-ins, counted separately. Higher, because the
  people of a university or class may share one address.

0 turns one off. A refused question is saved in the chat with the message about it, like one that
failed; only so many of them a minute, so that a program cannot fill the database. Counted in memory: a restart starts again, and with ``BACKEND_WORKERS`` above 1
each worker counts for itself.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections import deque

from fastapi import HTTPException

from api.visitor import known_address
from session.owner import ChatOwner

logger = logging.getLogger("api.rate_limit")

WINDOW = 60.0  # seconds
# Refused questions that are saved, per minute
SAVED_PER_VISITOR = 10
SAVED_PER_ADDRESS = 60


class Counter:
    """The times of each visitor's requests in the last minute."""

    def __init__(self) -> None:
        self._times: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()
        self._cleaned = 0.0

    def wait(self, key: tuple[str, str], limit: int) -> int:
        """Counts a request and returns 0, or the seconds to wait if there were too many.
        Refused requests do not count, so waiting always helps."""
        now = time.monotonic()
        with self._lock:
            self._forget_old(now)
            times = self._times.setdefault(key, deque())
            while times and now - times[0] >= WINDOW:
                times.popleft()
            if len(times) >= limit:
                return max(1, math.ceil(WINDOW - (now - times[-limit])))
            times.append(now)
            return 0

    def _forget_old(self, now: float) -> None:
        if now - self._cleaned < WINDOW:
            return
        self._cleaned = now
        self._times = {key: t for key, t in self._times.items() if t and now - t[-1] < WINDOW}


counter = Counter()
_warned = False


def _limit(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, "").strip() or default))
    except ValueError:
        return default


def _check(kind: str, visitor: str | None, limit: int, message: str) -> None:
    if not visitor or not limit:
        return
    seconds = counter.wait((kind, visitor), limit)
    if seconds:
        raise HTTPException(
            status_code=429,
            detail={
                "code": "too_many_requests",
                "message": f"{message} Please try again in {seconds} second{'s' * (seconds > 1)}.",
            },
            headers={"Retry-After": str(seconds)},
        )


def _check_address(kind: str, message: str) -> None:
    global _warned
    address = known_address()
    if address is None and not _warned:
        _warned = True
        logger.warning(
            "Requests come without the visitor's address, so RATE_LIMIT_ADDRESS does not work for "
            "them. Normal on your own computer; otherwise see docs/auth-sessions.md, Request limit."
        )
    _check(kind, address, _limit("RATE_LIMIT_ADDRESS", 60), message)


def limit_sign_ins() -> None:
    _check_address("sign-in", "Too many sign-ins from your network in a short time.")


def limit_questions(owner: ChatOwner) -> None:
    _check(
        "visitor",
        owner.user_id or owner.browser_id,
        _limit("RATE_LIMIT_VISITOR", 10),
        "You have asked many questions in a short time.",
    )
    _check_address("question", "Too many questions from your network in a short time.")


def may_save_refused(owner: ChatOwner) -> bool:
    """Whether one more refused question of this visitor is saved."""
    if counter.wait(("saved", owner.user_id or owner.browser_id), SAVED_PER_VISITOR):
        return False
    address = known_address()
    return not (address and counter.wait(("saved from", address), SAVED_PER_ADDRESS))
