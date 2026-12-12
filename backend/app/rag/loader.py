import re
from pathlib import Path

from langchain_community.document_loaders import Docx2txtLoader, PyPDFLoader, TextLoader
from langchain_core.documents import Document


def _clean_whitespace(text: str) -> str:
    """Normalize horizontal whitespace and collapse excessive blank lines."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _infer_allowed_roles(path: Path) -> str:
    """Tag manager-only policy files so retrieval enforces role filtering."""
    return "manager" if "manager" in path.stem.lower() else "employee"


def _split_markdown_sections(doc: Document, source: str, allowed_roles: str) -> list[Document]:
    """Split a Markdown document into per-heading sections with section metadata."""
    text = _clean_whitespace(doc.page_content)
    if not text:
        return []

    parts = re.split(r"(?=^##\s+.+$)", text, flags=re.MULTILINE)
    title = ""
    section_docs: list[Document] = []

    for part in parts:
        block = part.strip()
        if not block:
            continue
        first_line = block.splitlines()[0].strip()
        if first_line.startswith("# ") and not first_line.startswith("## "):
            title = first_line.lstrip("# ").strip()
            body = "\n".join(block.splitlines()[1:]).strip()
            if not body:
                continue
            section = title
            content = block
        elif first_line.startswith("## "):
            section = first_line.lstrip("# ").strip()
            content = block
        else:
            section = title or "General"
            content = block

        section_docs.append(
            Document(
                page_content=content,
                metadata={
                    "source": source,
                    "section": section,
                    "allowed_roles": allowed_roles,
                },
            )
        )

    return section_docs


def load_documents(folder: str | Path) -> list[Document]:
    """Load PDF, DOCX, and Markdown documents from a folder with normalized metadata."""
    root = Path(folder)
    if not root.exists():
        raise FileNotFoundError(f"Policy folder not found: {root}")

    documents: list[Document] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue

        suffix = path.suffix.lower()
        source = path.name
        allowed_roles = _infer_allowed_roles(path)

        if suffix == ".pdf":
            loaded = PyPDFLoader(str(path)).load()
            for doc in loaded:
                content = _clean_whitespace(doc.page_content)
                if not content:
                    continue
                page_num = int(doc.metadata.get("page", 0)) + 1
                documents.append(
                    Document(
                        page_content=content,
                        metadata={
                            "source": source,
                            "page": page_num,
                            "section": f"Page {page_num}",
                            "allowed_roles": allowed_roles,
                        },
                    )
                )
        elif suffix == ".docx":
            loaded = Docx2txtLoader(str(path)).load()
            for doc in loaded:
                content = _clean_whitespace(doc.page_content)
                if not content:
                    continue
                first_line = content.splitlines()[0].strip()
                section = first_line[:80] if first_line else "General"
                documents.append(
                    Document(
                        page_content=content,
                        metadata={
                            "source": source,
                            "section": section,
                            "allowed_roles": allowed_roles,
                        },
                    )
                )
        elif suffix in {".md", ".markdown"}:
            loaded = TextLoader(str(path), encoding="utf-8").load()
            for doc in loaded:
                documents.extend(_split_markdown_sections(doc, source, allowed_roles))

    return documents
