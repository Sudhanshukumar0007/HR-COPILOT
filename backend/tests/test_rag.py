import hashlib
import math
import re
from pathlib import Path

from langchain_core.embeddings import Embeddings

from app.rag.chain import ABSTAIN_MESSAGE, answer
from app.rag.chunker import split
from app.rag.loader import load_documents
from app.rag.retriever import retrieve
from app.rag.vectorstore import GeminiEmbeddings, get_store, upsert

POLICIES_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "policies"


class ExplodingLLM:
    def invoke(self, _messages):
        raise AssertionError("LLM must not be called when there is no evidence")


class FakeEmbeddingClient:
    class Models:
        @staticmethod
        def embed_content(*, model, contents, config):
            assert model == "gemini-embedding-001"
            assert config == {
                "task_type": "RETRIEVAL_QUERY",
                "output_dimensionality": 768,
            }
            texts = contents if isinstance(contents, list) else [contents]
            return type(
                "Response",
                (),
                {"embeddings": [type("Embedding", (), {"values": [float(len(text))]})() for text in texts]},
            )()

    models = Models()


class TestEmbeddings(Embeddings):
    """Small deterministic test-only vectors; production uses Gemini exclusively."""

    @staticmethod
    def _embed(text: str) -> list[float]:
        vector = [0.0] * 2048
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            index = int(hashlib.sha256(token.encode()).hexdigest()[:8], 16) % len(vector)
            vector[index] += 1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


def test_gemini_embedding_adapter_uses_retrieval_query_config():
    embeddings = GeminiEmbeddings(
        model_name="gemini-embedding-001",
        api_key="test-only",
        dimensions=768,
        client=FakeEmbeddingClient(),
    )

    assert embeddings.embed_query("casual leave") == [12.0]


def test_chunk_metadata_preserved():
    docs = load_documents(POLICIES_DIR)
    chunks = split(docs)
    assert len(chunks) >= 9

    for chunk in chunks:
        assert "source" in chunk.metadata
        assert "section" in chunk.metadata
        assert chunk.metadata.get("allowed_roles") in {"employee", "manager"}

    manager_chunks = [c for c in chunks if c.metadata["source"] == "manager_guidelines.md"]
    assert manager_chunks
    assert all(c.metadata["allowed_roles"] == "manager" for c in manager_chunks)


def test_role_filter_blocks_manager_docs_for_employee(tmp_path):
    store = get_store(tmp_path / "chroma", embedding_function=TestEmbeddings())
    chunks = split(load_documents(POLICIES_DIR))
    upsert(chunks, store=store)

    query = "How should managers approve leave requests and check team coverage?"
    emp_docs = retrieve(query, role="employee", store=store)
    mgr_docs = retrieve(query, role="manager", store=store)

    assert all(doc.metadata["allowed_roles"] == "employee" for doc in emp_docs)
    assert all(doc.metadata["source"] != "manager_guidelines.md" for doc in emp_docs)
    assert any(doc.metadata["source"] == "manager_guidelines.md" for doc in mgr_docs)


def test_abstains_without_llm_when_no_evidence(tmp_path):
    store = get_store(tmp_path / "chroma", embedding_function=TestEmbeddings())
    chunks = split(load_documents(POLICIES_DIR))
    upsert(chunks, store=store)

    result = answer(
        "How do I bake sourdough bread at home?",
        role="employee",
        llm=ExplodingLLM(),
        store=store,
    )
    assert result["answer"] == ABSTAIN_MESSAGE
    assert result["sources"] == []
