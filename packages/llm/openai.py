import os

from langchain_openai import ChatOpenAI

from .base import ChatLLM
from .pool import shared_http_client


def create_openai_llm(
    model: str,
    temperature: float | None,
    timeout: float = 60.0,
    reasoning_effort: str | None = None,
) -> ChatLLM:
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise ValueError("OPENAI_API_KEY is not set. Add it to .env in the project root.")
    # A timeout stops a stalled provider call from holding a worker thread forever.
    options: dict = {}
    if temperature is not None:
        options["temperature"] = temperature
    if reasoning_effort:
        options["reasoning_effort"] = reasoning_effort
    return ChatOpenAI(
        model=model,
        api_key=key,
        timeout=timeout,
        max_retries=2,
        stream_usage=True,  # report the tokens of streamed answers too
        # Reuse the process's keep-alive connections to the API (see llm/pool.py).
        http_client=shared_http_client(),
        **options,
    )
