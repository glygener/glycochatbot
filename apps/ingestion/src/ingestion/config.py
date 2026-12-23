import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from glyco_chroma.settings import find_project_root
from llm.config import load_ingest_settings

DEFAULT_CORPUS = "corpus"  # folder in the project root
DEFAULT_PDF_NAME = "Essential_of_Glycobiology_4E_EPUB_V5_InterVenn.pdf"
CONVERTED_TXT_NAME = "glycobiology.txt"
LEGACY_CONVERTED_TXT_NAME = "Essential_of_Glycobiology_4E_EPUB_V5_InterVenn (1)_extracted.txt"
FALLBACK_TXT_NAME = "fallback_glycobiology.txt"


def corpus_files(path: Path) -> list[Path]:
    """The files to ingest: ``path`` itself, or every PDF in it (and in its subfolders)."""
    if path.is_file():
        return [path]
    return sorted(
        file for file in path.rglob("*")
        if file.suffix.lower() == ".pdf" and file.is_file() and not file.name.startswith(".")
    )


def resolve_corpus_path(project_root: Path, data_dir: Path) -> Path:
    """The PDF, or the folder of PDFs, named by PDF_PATH or CORPUS_PATH."""
    env_path = os.getenv("PDF_PATH") or os.getenv("CORPUS_PATH")
    if env_path:
        resolved = Path(env_path)
        if not resolved.is_absolute() and (
            (project_root / resolved).exists() or not resolved.exists()
        ):
            resolved = project_root / resolved
        if resolved.is_file() or (resolved.is_dir() and corpus_files(resolved)):
            return resolved
        hint = ""
        if resolved.is_dir():
            # Docker creates an empty directory when the file or folder is missing on the host.
            hint = (
                f": the folder has no PDFs. Put the books and papers in {DEFAULT_CORPUS}/, or "
                "set CORPUS_PATH in .env to a PDF or a folder of PDFs in the project"
            )
        raise FileNotFoundError(f"Nothing to ingest at {resolved}{hint}")

    corpus = project_root / DEFAULT_CORPUS
    if corpus.is_dir() and corpus_files(corpus):
        return corpus

    # Where the textbook was kept before the corpus folder.
    pdf_path = project_root / DEFAULT_PDF_NAME
    if pdf_path.exists() and pdf_path.is_file():
        return pdf_path

    converted_dir = data_dir / "converted"
    for name in (CONVERTED_TXT_NAME, LEGACY_CONVERTED_TXT_NAME, FALLBACK_TXT_NAME):
        candidate = converted_dir / name
        if candidate.exists() and candidate.is_file():
            return candidate

    raise FileNotFoundError(
        f"No corpus found. Put {DEFAULT_PDF_NAME} and any other PDFs in {DEFAULT_CORPUS}/, "
        "or set CORPUS_PATH in .env to a PDF or a folder of PDFs in the project."
    )


@dataclass(frozen=True)
class IngestionConfig:
    project_root: Path
    pdf_path: Path
    chroma_dir: Path
    collection_name: str = "glyco_corpus"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chunk_size: int = 1000
    chunk_overlap: int = 200
    chunking: str = "page"  # "page" or "section" (see ingestion/sections.py)
    captions: str = "inline"
    drop_back_matter: bool = True

    @classmethod
    def from_env(cls, start: Path | None = None) -> "IngestionConfig":
        project_root = find_project_root(start)
        load_dotenv(project_root / ".env")

        data_dir = Path(os.getenv("DATA_DIR", project_root / "data"))
        resolved_pdf = resolve_corpus_path(project_root, data_dir)
        ingest = load_ingest_settings(project_root)

        return cls(
            project_root=project_root,
            pdf_path=resolved_pdf,
            chroma_dir=data_dir / "chroma",
            collection_name=os.getenv("CHROMA_COLLECTION", "glyco_corpus"),
            embedding_model=ingest.embedding_model,
            chunk_size=ingest.chunk_size,
            chunk_overlap=ingest.chunk_overlap,
            chunking=ingest.chunking,
            captions=ingest.captions,
            drop_back_matter=ingest.drop_back_matter,
        )

    @property
    def hf_token(self) -> str:
        token = os.getenv("HF_TOKEN")
        if not token:
            raise ValueError("HF_TOKEN is not set. Add it to .env in the project root.")
        return token
