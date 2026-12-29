from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_LLM_OPTION = "free"
DEFAULT_CONFIG_RELATIVE = Path("config") / "llms.json"


@dataclass(frozen=True)
class LLMOption:
    key: str
    display_name: str
    provider: str
    model: str
    # None leaves the provider default; newer reasoning models only accept their default.
    temperature: float | None
    chunk_size: int
    chunk_overlap: int
    top_k_retrieval: int
    top_k_rerank: int
    min_rerank_score: float
    ranking_strategy: str
    prompt_dir: str
    top_k_routed: int = 4
    # Candidates that keyword search adds to those of the search by meaning. 0 turns it off.
    keyword_candidates: int = 10
    max_chunks_per_chapter: int = 3
    request_timeout: float = 60.0
    history_turns: int = 3
    rewrite_follow_ups: bool = True
    # OpenAI reasoning models: "none", "low", "medium", "high" or "xhigh". None = not sent.
    reasoning_effort: str | None = None
    # Sub-question search: split the question into up to this many search queries and add
    # the best chunks found for each. 0 turns it off.
    sub_queries: int = 0
    sub_query_chunks: int = 3
    # Candidates reranked per sub-query; fewer keeps the CPU reranker fast.
    sub_query_candidates: int = 10
    max_extra_chunks: int = 6
    # Chunks added by a deeper search on the question itself, on top of max_extra_chunks.
    question_chunks: int = 0
    planner_reasoning_effort: str | None = "low"
    # Earlier questions that the planner gets with the start of their answer (about 175 tokens each).
    planner_earlier_answers: int = 10
    # "Related chapters": keep a chapter only if its best chunk scored within this margin
    # of the top chunk, and show at most max_related_chapters. None keeps them all.
    related_score_margin: float | None = None
    max_related_chapters: int | None = None


@dataclass(frozen=True)
class IngestSettings:
    embedding_model: str
    chunk_size: int
    chunk_overlap: int
    reranker_model: str
    chunking: str = "page"
    captions: str = "inline"
    drop_back_matter: bool = True


def llm_config_path(project_root: Path) -> Path:
    override = os.getenv("LLM_CONFIG_PATH")
    if override:
        return Path(override)
    return project_root / DEFAULT_CONFIG_RELATIVE


def load_llm_catalog(project_root: Path) -> dict:
    path = llm_config_path(project_root)
    if not path.exists():
        raise FileNotFoundError(
            f"LLM config not found: {path}. Expected config/llms.json at the project root."
        )
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def available_llm_keys(catalog: dict) -> list[str]:
    options = catalog.get("options") or {}
    return sorted(options.keys())


def resolve_llm_option(project_root: Path) -> LLMOption:
    catalog = load_llm_catalog(project_root)
    default = str(catalog.get("default") or DEFAULT_LLM_OPTION).strip().lower()
    raw = os.getenv("LLM_OPTION")
    key = (raw or default or DEFAULT_LLM_OPTION).strip().lower()
    if not key:
        key = DEFAULT_LLM_OPTION

    options = catalog.get("options") or {}
    if key not in options:
        known = ", ".join(available_llm_keys(catalog)) or "(none)"
        raise ValueError(f"Unknown LLM_OPTION={key!r}. Valid keys: {known}")

    data = options[key]
    return LLMOption(
        key=key,
        display_name=str(data.get("display_name") or key),
        provider=str(data["provider"]).strip().lower(),
        model=str(data["model"]),
        temperature=None if data.get("temperature", 0.0) is None else float(data.get("temperature", 0.0)),
        chunk_size=int(data.get("chunk_size", 1000)),
        chunk_overlap=int(data.get("chunk_overlap", 200)),
        top_k_retrieval=int(data.get("top_k_retrieval", 20)),
        top_k_rerank=int(data.get("top_k_rerank", 5)),
        min_rerank_score=float(data.get("min_rerank_score", -2.0)),
        ranking_strategy=str(data.get("ranking_strategy") or "cross_encoder"),
        prompt_dir=str(data.get("prompt_dir") or f"prompts/{key}"),
        top_k_routed=int(data.get("top_k_routed", 4)),
        keyword_candidates=int(data.get("keyword_candidates", 10)),
        max_chunks_per_chapter=int(data.get("max_chunks_per_chapter", 3)),
        request_timeout=float(data.get("request_timeout", 60.0)),
        history_turns=int(data.get("history_turns", 3)),
        rewrite_follow_ups=bool(data.get("rewrite_follow_ups", True)),
        reasoning_effort=(str(data["reasoning_effort"]).strip().lower() if data.get("reasoning_effort") else None),
        sub_queries=int(data.get("sub_queries", 0)),
        sub_query_chunks=int(data.get("sub_query_chunks", 3)),
        sub_query_candidates=int(data.get("sub_query_candidates", 10)),
        max_extra_chunks=int(data.get("max_extra_chunks", 6)),
        question_chunks=int(data.get("question_chunks", 0)),
        planner_reasoning_effort=(
            str(data.get("planner_reasoning_effort", "low")).strip().lower()
            if data.get("planner_reasoning_effort", "low") else None
        ),
        planner_earlier_answers=int(data.get("planner_earlier_answers", 10)),
        related_score_margin=(
            float(data["related_score_margin"]) if data.get("related_score_margin") is not None else None
        ),
        max_related_chapters=(
            int(data["max_related_chapters"]) if data.get("max_related_chapters") is not None else None
        ),
    )


def load_ingest_settings(project_root: Path) -> IngestSettings:
    """Embedding/chunk settings. Always the free MiniLM path; ignores LLM_OPTION."""
    catalog = load_llm_catalog(project_root)
    ingest = catalog.get("ingest") or {}
    reranker = catalog.get("reranker") or {}
    return IngestSettings(
        embedding_model=str(
            ingest.get("embedding_model") or "sentence-transformers/all-MiniLM-L6-v2"
        ),
        chunk_size=int(ingest.get("chunk_size", 1000)),
        chunk_overlap=int(ingest.get("chunk_overlap", 200)),
        reranker_model=str(reranker.get("model") or "cross-encoder/ms-marco-MiniLM-L-6-v2"),
        chunking=str(ingest.get("chunking") or "page").lower(),
        captions=str(ingest.get("captions") or "inline").lower(),
        drop_back_matter=bool(ingest.get("drop_back_matter", True)),
    )
