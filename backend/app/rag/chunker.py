from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter


def split(
    docs: list[Document],
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[Document]:
    """Split documents into overlapping chunks while preserving all metadata."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    chunks = splitter.split_documents(docs)
    for idx, chunk in enumerate(chunks):
        chunk.metadata = {**chunk.metadata, "chunk_index": idx}
    return chunks
