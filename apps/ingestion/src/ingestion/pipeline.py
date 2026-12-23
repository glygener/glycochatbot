import logging
from pathlib import Path

import chromadb
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings

from glyco_chroma.settings import ChromaSettings
from glyco_chroma.store import load_vectorstore, store_documents

from .chapters import annotate_documents, is_main_book
from .chunker import chunk_documents
from .config import IngestionConfig, corpus_files
from .embedder import create_embeddings
from .library import annotate_library_document, document_name, load_details, read_outline
from .loader import load_documents

logger = logging.getLogger(__name__)


class IngestionPipeline:
    def __init__(self, config: IngestionConfig | None = None) -> None:
        self.config = config or IngestionConfig.from_env()
        self.embeddings: HuggingFaceEmbeddings | None = None
        self.vectorstore: Chroma | None = None

    def _chroma_settings(self) -> ChromaSettings:
        return ChromaSettings.from_env(
            collection_name=self.config.collection_name,
            chroma_dir=self.config.chroma_dir,
        )

    def build_chunks(self) -> list[Document]:
        """Read and split every PDF. One unreadable file is reported, not fatal."""
        files = corpus_files(self.config.pdf_path)
        folder = self.config.pdf_path if self.config.pdf_path.is_dir() else self.config.pdf_path.parent
        details = load_details(folder)
        chunks: list[Document] = []
        names: set[str] = set()
        skipped: list[str] = []
        for file in files:
            print(f"[ingestion] reading {file.name}")
            try:
                pages = load_documents(file)
                if not any((page.page_content or "").strip() for page in pages):
                    raise ValueError("no text found (a scanned PDF needs text recognition first)")
                new = self._chunk_file(file, pages, details.get(file.name, {}), names)
            except Exception as exc:
                logger.warning("Skipped %s: %s", file, exc)
                skipped.append(f"{file.name}: {exc}")
                continue
            print(f"[ingestion]   {len(pages)} pages, {len(new)} passages: {new[0].metadata['book_name']}")
            chunks.extend(new)
        for index, chunk in enumerate(chunks):
            chunk.metadata["chunk_index"] = index
        print(f"[ingestion] {len(files) - len(skipped)} of {len(files)} files read, {len(chunks)} passages")
        for line in skipped:
            print(f"[ingestion] WARNING: skipped {line}")
        if not chunks:
            raise RuntimeError("Nothing was read, so the existing index was left as it is.")
        return chunks

    def _chunk_file(
        self, file: Path, pages: list[Document], details: dict, names: set[str]
    ) -> list[Document]:
        # A .txt corpus is always a converted copy of the main textbook.
        if file.suffix.lower() == ".txt" or is_main_book(pages):
            chunks = chunk_documents(annotate_documents(pages), self.config)
            name = chunks[0].metadata["book_name"]
            if name in names:
                raise ValueError(f"a second copy of {name}")
            names.add(name)
            return chunks
        name = document_name(file, pages[0].metadata.get("title"), details)
        if name in names:  # citations and ranking tell documents apart by name
            name = f"{name} ({file.stem})"
        chunks = chunk_documents(
            annotate_library_document(
                pages, name, details.get("url"), read_outline(file), self.config.drop_back_matter,
                kind=details.get("type"),
            ),
            self.config,
            main_book=False,
        )
        if not chunks:
            raise ValueError("no usable text")
        names.add(name)
        return chunks

    def get_embeddings(self) -> HuggingFaceEmbeddings:
        if self.embeddings is None:
            self.embeddings = create_embeddings(self.config)
        return self.embeddings

    def store(self, chunks: list[Document]) -> Chroma:
        embeddings = self.get_embeddings()
        settings = self._chroma_settings()
        _replace_collection(settings)
        self.vectorstore = store_documents(settings, embeddings, chunks)
        return self.vectorstore

    def load_vectorstore(self) -> Chroma:
        self.vectorstore = load_vectorstore(self._chroma_settings(), self.get_embeddings())
        return self.vectorstore

    def run(self) -> Chroma:
        return self.store(self.build_chunks())

    def similarity_search(self, query: str, k: int = 3) -> list[Document]:
        vectorstore = self.vectorstore or self.load_vectorstore()
        return vectorstore.similarity_search(query, k=k)


def _replace_collection(settings) -> None:
    try:
        if settings.use_http:
            client = chromadb.HttpClient(host=settings.host, port=settings.port)
        else:
            if settings.chroma_dir is None:
                return
            settings.chroma_dir.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(path=str(settings.chroma_dir))
        client.delete_collection(settings.collection_name)
    except Exception as exc:
        message = str(exc).lower()
        if "does not exist" in message or "not found" in message:
            return
        raise


if __name__ == "__main__":
    pipeline = IngestionPipeline()
    pipeline.run()

    query = "What are glycans?"
    results = pipeline.similarity_search(query, k=3)

    settings = pipeline._chroma_settings()
    print(f"Stored in collection: {pipeline.config.collection_name}")
    if settings.use_http:
        print(f"Chroma server: {settings.host}:{settings.port}")
    else:
        print(f"Persist directory: {pipeline.config.chroma_dir}")
    print(f"\nQuery: {query}\n")

    for i, doc in enumerate(results, start=1):
        print(f"--- Result {i} ---")
        print(doc.page_content[:400])
        print(doc.metadata)
        print()
