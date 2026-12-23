import json
import re
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from .config import IngestionConfig
from .sections import build_section_documents

# Repeated running header printed on every page of the converted text corpus.
_RUNNING_HEADER = "Essentials of Glycobiology, Fourth Edition"


def chunk_header(metadata: dict) -> str:
    """Short heading prepended to every chunk so its chapter is part of the embedding.

    Questions such as "what are N-glycans?" then match chunks from Chapter 9: N-Glycans
    even when the passage itself never repeats the chapter title.
    """
    number = metadata.get("chapter_number")
    name = metadata.get("chapter_name")
    section = metadata.get("section")
    if section == "document":
        return f"[{metadata['book_name']}]"
    if metadata.get("other_book"):
        chapter = f"Chapter {number}: {name}" if number is not None else name
        return f"[{metadata['book_name']} > {chapter}]"
    if number is not None and name:
        label = f"Chapter {number}: {name}"
        if section == "study_guide":
            label += " (study questions)"
        section_title = metadata.get("section_title")
        if section_title:
            label += f" > {section_title}"
        return f"[{label}]"
    if name:
        return f"[{name}]"
    return ""


def chunk_documents(
    documents: list[Document],
    config: IngestionConfig,
    main_book: bool = True,
) -> list[Document]:
    """Split pages into passages. The section and figure rules fit the main textbook only."""
    if main_book and getattr(config, "chunking", "page") == "section":
        documents = build_section_documents(
            documents,
            captions=getattr(config, "captions", "inline"),
            drop_back_matter=getattr(config, "drop_back_matter", True),
        )
    if main_book:
        documents = documents + figure_text_documents(
            documents, load_figure_text(getattr(config, "project_root", None))
        )
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=config.chunk_size,
        chunk_overlap=config.chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    cleaned = [
        Document(page_content=_strip_running_header(doc.page_content), metadata=doc.metadata)
        for doc in documents
    ]
    chunks = splitter.split_documents(cleaned)
    for index, chunk in enumerate(chunks):
        header = chunk_header(chunk.metadata)
        if header:
            chunk.page_content = f"{header}\n{chunk.page_content}"
        chunk.metadata["chunk_index"] = index
    return [chunk for chunk in chunks if chunk.page_content.strip()]


def _strip_running_header(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip() != _RUNNING_HEADER]
    return "\n".join(lines)


def load_figure_text(project_root: Path | None) -> dict[str, str]:
    """Figure descriptions from config/figure_text.json ({} when the file is absent)."""
    if project_root is None:
        return {}
    path = Path(project_root) / "config" / "figure_text.json"
    if not path.exists():
        return {}
    return dict(json.loads(path.read_text()).get("figures", {}))


def figure_text_documents(documents: list[Document], figures: dict[str, str]) -> list[Document]:
    """One document per described figure, placed where the figure's caption is.

    Some figures (for example the list of common monosaccharides in Figure 2.4) carry
    information that appears only in the image. Their description is added as its own
    document with the metadata (chapter, section, page) of the text holding the caption.
    """
    out = []
    for number, text in figures.items():
        caption = re.compile(rf"FIGURE\s+{re.escape(number)}\.\s")
        home = next((doc for doc in documents if caption.search(doc.page_content)), None)
        if home is None:
            continue
        metadata = dict(home.metadata)
        metadata["content_type"] = "figure_text"
        metadata["figure"] = number
        out.append(Document(page_content=text, metadata=metadata))
    return out
