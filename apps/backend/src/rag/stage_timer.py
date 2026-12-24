"""How long each step of an answer took; for the server log and
``messages.step_seconds``, not shown to users."""

import time


class StageTimer:
    def __init__(self) -> None:
        self._start = self._last = time.monotonic()
        self._steps: dict[str, float] = {}

    def done(self, step: str) -> None:
        """Ends ``step``, which began when the one before it ended."""
        now = time.monotonic()
        self._steps[step] = round(now - self._last, 2)
        self._last = now

    def seconds(self) -> dict[str, float]:
        return {**self._steps, "total": round(self._last - self._start, 2)}

    def __str__(self) -> str:
        steps = ", ".join(f"{step} {seconds:.1f}s" for step, seconds in self._steps.items())
        return f"{self._last - self._start:.1f}s ({steps})"
