"""An answer that is still being written: its text so far, fit to show to the reader.

The model replies with JSON, {"answer": "...", ...}. ``answer_so_far`` reads the answer from the
part received up to now; ``readable`` hides what is only half there, such as "[SOURCE 1".
"""

import json
import re

_ANSWER = re.compile(r'"answer"\s*:\s*"((?:[^"\\]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*)')
# A source marker at the very end that may go on: "[SOURCE 1", "(SOURCE 2,", "SOURCE 1" (of 12).
_OPEN_MARKER = re.compile(
    r"\s*(?:\[[^\]\n]*|\((?:\s*SOURCE[^)\n]*|\s*S?O?U?R?C?E?)|\bSO(?:U(?:R(?:C(?:ES?[\s\d,;&]*)?)?)?)?)$"
)


def answer_so_far(text: str) -> str:
    match = _ANSWER.search(text)
    if not match:
        return ""
    answer = json.loads(f'"{match.group(1)}"', strict=False)
    return re.sub(r"[\ud800-\udbff]$", "", answer)  # first half of an emoji


def readable(answer: str) -> str:
    """Without an unfinished source marker at the end."""
    return _OPEN_MARKER.sub("", answer)


def close_emphasis(text: str) -> str:
    """Close **bold** and *italics* that are still open, so no asterisks show up meanwhile."""
    head, newline, line = text.rpartition("\n")
    line = re.sub(r"\s*\*+$", "", line)
    if line.count("**") % 2:
        line += "**"
    singles = re.findall(r"\*(?=\S)|(?<=\S)\*", line.replace("**", ""))
    if len(singles) % 2:
        line += "*"
    return head + newline + line
