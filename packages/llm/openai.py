import os

from langchain_openai import ChatOpenAI

from .base import ChatLLM


def create_openai_llm(model: str, temperature: float, timeout: float = 60.0) -> ChatLLM:
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise ValueError("OPENAI_API_KEY is not set. Add it to .env in the project root.")
    # A timeout stops a stalled provider call from holding a worker thread forever.
    return ChatOpenAI(
        model=model,
        temperature=temperature,
        api_key=key,
        timeout=timeout,
        max_retries=2,
    )
