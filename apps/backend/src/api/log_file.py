"""The server log as text files, one per day, in the folder ``LOG_DIR``.

The same lines go to the console (``docker logs``), but those are deleted with the container.
Every process adds to the day's file and none renames it, so several workers can share it.
"""

from __future__ import annotations

import logging
import os
from datetime import date, timedelta
from pathlib import Path

from api.visitor import visitor_ip

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
FILE_FORMAT = "%(asctime)s %(levelname)s %(ip)s %(name)s: %(message)s"  # with the visitor's address
LONGEST = 36500  # more days than this are the same as "infinite"

logger = logging.getLogger("api.log")


class DailyFile(logging.FileHandler):
    """Writes to ``backend-<date>.log`` and deletes the ones more than ``days`` days
    old, counted from today; ``None`` keeps all."""

    def __init__(self, folder: Path, days: int | None) -> None:
        self.folder, self.days, self.today = folder, days, date.today()
        super().__init__(self._path(), encoding="utf-8")
        self._delete_old()

    def _path(self) -> Path:
        return self.folder / f"backend-{self.today}.log"

    def emit(self, record: logging.LogRecord) -> None:
        if date.today() != self.today:
            self.today = date.today()
            if self.stream:
                self.stream.close()
            self.baseFilename = str(self._path().absolute())
            self.stream = self._open()
            self._delete_old()
        super().emit(record)

    def _delete_old(self) -> None:
        if self.days is None:
            return
        oldest = f"backend-{self.today - timedelta(days=self.days)}.log"
        for path in self.folder.glob("backend-????-??-??.log"):
            if path.name < oldest:
                path.unlink(missing_ok=True)  # another worker may have been faster


def _no_health_checks(record: logging.LogRecord) -> bool:
    return not (record.name == "uvicorn.access" and "/health " in record.getMessage())


def _add_ip(record: logging.LogRecord) -> bool:
    record.ip = visitor_ip.get()
    return True


def _setting() -> str:
    return os.getenv("LOG_DAYS", "").strip().lower()


def _days() -> int | None:
    """LOG_DAYS: a number of days, or ``infinite`` (the default, also ``0``) to never delete a file."""
    value = _setting()
    if value in ("", "infinite"):
        return None
    try:
        days = int(value)
    except ValueError:
        logger.warning("LOG_DAYS=%r is not a number, infinite or nolog; no log file is deleted", value)
        return None
    return days if 1 <= days <= LONGEST else None


def start_log_file() -> DailyFile | None:
    """With LOG_DAYS=nolog, without LOG_DIR, or if the folder cannot be written, only the console
    has the log."""
    folder = os.getenv("LOG_DIR", "").strip()
    if not folder or _setting() == "nolog":
        return None
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        handler = DailyFile(Path(folder), _days())
    except OSError as exc:
        logger.warning("No log file, LOG_DIR cannot be written: %s", exc)
        return None
    handler.setFormatter(logging.Formatter(FILE_FORMAT))
    handler.addFilter(_no_health_checks)
    handler.addFilter(_add_ip)
    # uvicorn's own loggers do not pass their lines on to the root logger.
    for name in ("", "uvicorn", "uvicorn.access"):
        logging.getLogger(name).addHandler(handler)
    return handler
