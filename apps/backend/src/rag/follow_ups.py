"""Does a message in a chat plainly point to something said before? Decided without an LLM call.

Such a message goes straight to the planner call that reads the conversation. Any other message
is first planned alone, and that call also says whether it is a follow-up (see pipeline.py). A
wrong guess here does not change the answer: both calls recognise complete questions.
"""

import re

_WORD = re.compile(r"[^\W_]+")
_POINTS_BACK = re.compile(
    r"\b(?:it|its|they|them|their|this|that|these|those|one|ones|you said|you mentioned|your|my"
    r"|above|previous|earlier|last|again|instead|else|also|too|more|other|another|same|both"
    r"|summari[sz]e|elaborate|continue|simpler|shorter|simply)\b"
    r"|^\W*(?:and|or|but|so|then|what about|how about|in|with|compare (?:with|to))\b",
    re.I,
)
VERY_SHORT = 2  # words: "Why not?", "Any treatment?"
LONG = 12  # words: "it" in a longer message mostly refers to something within the message


def points_back(message: str) -> bool:
    count = len(_WORD.findall(message))
    return count <= VERY_SHORT or (count < LONG and bool(_POINTS_BACK.search(message)))
