import hashlib
from functools import lru_cache
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings
from huggingface_hub import InferenceClient

from app.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
COLLECTION_NAME = "hr_policies"


class HuggingFaceRemoteEmbeddings(Embeddings):
    """Use Hugging Face hosted feature extraction without loading Torch locally."""

    def __init__(self, model_name: str, token: str) -> None:
        if not token:
            raise ValueError("HF_TOKEN is required when EMBEDDING_PROVIDER=hf")
        self.model_name = model_name
        self.client = InferenceClient(api_key=token, provider="auto")

    def _embed(self, texts: list[str]) -> list[list[float]]:
        result = self.client.feature_extraction(
            texts,
            model=self.model_name,
            normalize=True,
        )
        vectors = result.tolist()
        if vectors and isinstance(vectors[0][0], list):
            vectors = [
                [sum(values) / len(values) for values in zip(*vector)]
                for vector in vectors
            ]
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text])[0]


@lru_cache
def get_embeddings() -> Embeddings:
    """Return the configured local or hosted embedding implementation."""
    settings = get_settings()
    if settings.embedding_provider.lower() == "hf":
        return HuggingFaceRemoteEmbeddings(settings.embedding_model, settings.hf_token)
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
