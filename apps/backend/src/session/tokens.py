"""Size of a saved chat message in tokens (``messages.token_count``).

Counts the text and citations as stored, with the tokenizer family of the OpenAI models in
use. What the model really read and wrote is in ``input_tokens`` and ``output_tokens``, as
reported by the provider (llm/usage.py).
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


def message_tokens(content: str, citations_json: str | None) -> int:
    """Message text plus its saved citations."""
    return count_tokens(content) + count_tokens(citations_json or "")
