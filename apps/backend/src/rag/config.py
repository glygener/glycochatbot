import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from glyco_chroma.settings import find_project_root
from llm.config import LLMOption, load_ingest_settings, resolve_llm_option


@dataclass(frozen=True)
class RAGConfig:
    project_root: Path
    chroma_dir: Path
    llm: LLMOption
    collection_name: str = "glyco_corpus"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    ranking_strategy: str = "cross_encoder"

    @classmethod
    def from_env(cls, start: Path | None = None) -> "RAGConfig":
        project_root = find_project_root(start)
        load_dotenv(project_root / ".env")

        data_dir = Path(os.getenv("DATA_DIR", project_root / "data"))
        llm = resolve_llm_option(project_root)
        ingest = load_ingest_settings(project_root)

        return cls(
            project_root=project_root,
            chroma_dir=data_dir / "chroma",
            collection_name=os.getenv("CHROMA_COLLECTION", "glyco_corpus"),
            llm=llm,
            embedding_model=ingest.embedding_model,
            reranker_model=ingest.reranker_model,
            ranking_strategy=llm.ranking_strategy or "cross_encoder",
        )

    @property
    def llm_option(self) -> str:
        return self.llm.key

    @property
    def llm_provider(self) -> str:
        return self.llm.provider

    @property
    def llm_model(self) -> str:
        return self.llm.model

    @property
    def prompt_dir(self) -> str:
        return self.llm.prompt_dir

    @property
    def temperature(self) -> float | None:
        return self.llm.temperature

    @property
    def top_k_retrieval(self) -> int:
        return self.llm.top_k_retrieval

    @property
    def top_k_rerank(self) -> int:
        return self.llm.top_k_rerank

    @property
    def top_k_routed(self) -> int:
        return self.llm.top_k_routed

    @property
    def keyword_candidates(self) -> int:
        return self.llm.keyword_candidates

    @property
    def max_chunks_per_chapter(self) -> int:
        return self.llm.max_chunks_per_chapter

    @property
    def rewrite_follow_ups(self) -> bool:
        return self.llm.rewrite_follow_ups

    @property
    def history_turns(self) -> int:
        return self.llm.history_turns

    @property
    def sub_queries(self) -> int:
        return self.llm.sub_queries

    @property
    def sub_query_chunks(self) -> int:
        return self.llm.sub_query_chunks

    @property
    def sub_query_candidates(self) -> int:
        return self.llm.sub_query_candidates

    @property
    def max_extra_chunks(self) -> int:
        return self.llm.max_extra_chunks

    @property
    def searches_parts(self) -> bool:
        """Whether the planned searches are run. Without them the planner only reads the question."""
        return self.sub_queries > 0 and self.max_extra_chunks > 0

    @property
    def question_chunks(self) -> int:
        return self.llm.question_chunks

    @property
    def planner_earlier_answers(self) -> int:
        return self.llm.planner_earlier_answers

    @property
    def related_score_margin(self) -> float | None:
        return self.llm.related_score_margin

    @property
    def max_related_chapters(self) -> int | None:
        return self.llm.max_related_chapters

    @property
    def min_rerank_score(self) -> float:
        return self.llm.min_rerank_score

    @property
    def hf_token(self) -> str:
        token = os.getenv("HF_TOKEN")
        if not token:
            raise ValueError("HF_TOKEN is not set. Add it to .env in the project root.")
        return token
