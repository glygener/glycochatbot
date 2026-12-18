from .base import ChatLLM
from .config import LLMOption
from .groq import create_groq_llm
from .openai import create_openai_llm


def create_chat_llm(option: LLMOption) -> ChatLLM:
    if option.provider == "groq":
        temperature = 0.0 if option.temperature is None else option.temperature
        return create_groq_llm(option.model, temperature, option.request_timeout)
    if option.provider == "openai":
        return create_openai_llm(
            option.model,
            option.temperature,
            option.request_timeout,
            reasoning_effort=option.reasoning_effort,
        )
    raise ValueError(
        f"Unsupported LLM provider {option.provider!r} for option {option.key!r}. "
        "Supported providers: groq, openai."
    )
