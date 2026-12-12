from langchain_chroma import Chroma
from langchain_core.documents import Document

from app.rag.vectorstore import get_store

DEFAULT_RELEVANCE_THRESHOLD = 0.30


def _role_filter(role: str) -> dict:
    """Build a Chroma metadata filter enforcing least-privilege document access."""
    if role == "manager":
        return {"allowed_roles": {"$in": ["employee", "manager"]}}
    return {"allowed_roles": "employee"}


def retrieve(
    query: str,
    role: str = "employee",
    k: int = 4,
    threshold: float = DEFAULT_RELEVANCE_THRESHOLD,
    store: Chroma | None = None,
) -> list[Document]:
    """Retrieve relevant policy chunks filtered by role inside the vector query."""
    if not query or not query.strip():
        return []
    target_store = store or get_store()
    results = target_store.similarity_search_with_score(
        query,
        k=k,
        filter=_role_filter(role),
    )
    # Vector store uses cosine distance (0 = identical, 1 = orthogonal).
    return [doc for doc, distance in results if (1.0 - distance) >= threshold]
