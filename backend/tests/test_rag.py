from pathlib import Path

from app.rag.chain import ABSTAIN_MESSAGE, answer
from app.rag.chunker import split
from app.rag.loader import load_documents
from app.rag.retriever import retrieve
from app.rag.vectorstore import get_store, upsert

POLICIES_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "policies"


class ExplodingLLM:
    def invoke(self, _messages):
        raise AssertionError("LLM must not be called when there is no evidence")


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
    store = get_store(tmp_path / "chroma")
    chunks = split(load_documents(POLICIES_DIR))
    upsert(chunks, store=store)

    query = "How should managers approve leave requests and check team coverage?"
    emp_docs = retrieve(query, role="employee", store=store)
    mgr_docs = retrieve(query, role="manager", store=store)

    assert all(doc.metadata["allowed_roles"] == "employee" for doc in emp_docs)
    assert all(doc.metadata["source"] != "manager_guidelines.md" for doc in emp_docs)
    assert any(doc.metadata["source"] == "manager_guidelines.md" for doc in mgr_docs)


def test_abstains_without_llm_when_no_evidence(tmp_path):
    store = get_store(tmp_path / "chroma")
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
