"""Token count of a chat message (``messages.token_count``).

Counts the text as stored, with the tokenizer family of the OpenAI models in use. It is not
the billed usage of an answer: that also includes the prompt, the book passages and the
model's reasoning.
"""

import logging
from functools import lru_cache

logger = logging.getLogger(__name__)

ENCODING = "o200k_base"


@lru_cache
def _encoder():
    try:
        import tiktoken

        return tiktoken.get_encoding(ENCODING)
    except Exception:  # not installed, or its file could not be downloaded
        logger.exception("Tokenizer %s unavailable; token counts are estimated.", ENCODING)
        return None


def count_tokens(text: str) -> int:
    if not text:
        return 0
    encoder = _encoder()
    if encoder is None:
        return max(1, round(len(text) / 4))
    # A message may contain text such as "<|endoftext|>"; count it as plain text.
    return len(encoder.encode(text, disallowed_special=()))
