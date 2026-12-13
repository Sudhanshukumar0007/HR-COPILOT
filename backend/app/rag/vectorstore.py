import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any

from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings
from langchain_core.documents import Document

from app.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
COLLECTION_NAME = "hr_policies"


class GeminiEmbeddings(Embeddings):
    """Use Google's Gemini embedding API for documents and retrieval queries."""

    def __init__(
        self,
        model_name: str,
        api_key: str,
        dimensions: int,
        client: Any | None = None,
    ) -> None:
        if not api_key and client is None:
            raise ValueError("GEMINI_API_KEY is required when EMBEDDING_PROVIDER=gemini")
        self.model_name = model_name
        self.dimensions = dimensions
        self._types = None
        if client is None:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            self._types = types
        self.client = client

    def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        config = (
            self._types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=self.dimensions,
            )
            if self._types is not None
            else {"task_type": task_type, "output_dimensionality": self.dimensions}
        )
        result = self.client.models.embed_content(
            model=self.model_name,
            contents=texts,
            config=config,
        )
        return [list(embedding.values) for embedding in result.embeddings]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "RETRIEVAL_QUERY")[0]


@lru_cache
def get_embeddings() -> Embeddings:
    """Return the configured local or Gemini embedding implementation."""
    settings = get_settings()
    if settings.embedding_provider.lower() == "gemini":
        return GeminiEmbeddings(
            model_name=settings.gemini_embedding_model,
            api_key=settings.gemini_api_key,
            dimensions=settings.gemini_embedding_dimensions,
        )
    from langchain_huggingface import HuggingFaceEmbeddings

    try:
        return HuggingFaceEmbeddings(
            model_name=settings.embedding_model,
            model_kwargs={"local_files_only": True},
            encode_kwargs={"normalize_embeddings": True},
        )
    except OSError:
        return HuggingFaceEmbeddings(
            model_name=settings.embedding_model,
            encode_kwargs={"normalize_embeddings": True},
        )


def _resolve_persist_dir(persist_directory: str | Path | None = None) -> str:
    raw = Path(persist_directory) if persist_directory is not None else Path(get_settings().chroma_dir)
    if not raw.is_absolute():
        raw = BACKEND_DIR / raw
    raw.mkdir(parents=True, exist_ok=True)
    return str(raw)


def get_store(persist_directory: str | Path | None = None) -> Chroma:
    """Return persistent Chroma vector store configured for cosine similarity."""
    return Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=get_embeddings(),
        persist_directory=_resolve_persist_dir(persist_directory),
        collection_metadata={"hnsw:space": "cosine"},
    )


def _chunk_id(chunk: Document) -> str:
    meta = chunk.metadata or {}
    key = "|".join(
        [
            str(meta.get("source", "")),
            str(meta.get("section", "")),
            str(meta.get("page", "")),
            str(meta.get("allowed_roles", "")),
            str(meta.get("chunk_index", "")),
            chunk.page_content,
        ]
    )
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


def upsert(chunks: list[Document], store: Chroma | None = None) -> int:
    """Upsert document chunks using deterministic IDs so re-runs do not duplicate."""
    if not chunks:
        return 0
    target_store = store or get_store()
    ids = [_chunk_id(chunk) for chunk in chunks]
    target_store.add_documents(documents=chunks, ids=ids)
    return len(ids)
