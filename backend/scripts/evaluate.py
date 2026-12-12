import json
from pathlib import Path
import shutil
import tempfile

from app.rag.chunker import split
from app.rag.loader import load_documents
from app.rag.retriever import retrieve
from app.rag.vectorstore import get_store, upsert

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
POLICIES_DIR = ROOT_DIR / "data" / "policies"
EVAL_FILE = Path(__file__).resolve().parent.parent / "tests" / "eval_questions.json"


def evaluate_config(
    questions: list[dict],
    docs: list,
    chunk_size: int,
    chunk_overlap: int,
    k: int,
    threshold: float,
) -> dict:
    tmp_dir = tempfile.mkdtemp(prefix="hr_eval_")
    try:
        store = get_store(tmp_dir)
        chunks = split(docs, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        upsert(chunks, store=store)

        answerable = [q for q in questions if not q["should_abstain"]]
        abstainable = [q for q in questions if q["should_abstain"]]

        hits = 0
        for item in answerable:
            retrieved = retrieve(
                item["question"],
                role=item.get("role", "employee"),
                k=k,
                threshold=threshold,
                store=store,
            )
            sources = {doc.metadata.get("source") for doc in retrieved}
            if item["expected_source"] in sources:
                hits += 1

        abstain_correct = 0
        for item in abstainable:
            retrieved = retrieve(
                item["question"],
                role=item.get("role", "employee"),
                k=k,
                threshold=threshold,
                store=store,
            )
            if len(retrieved) == 0:
                abstain_correct += 1

        hit_rate = hits / len(answerable) if answerable else 0.0
        abstain_acc = abstain_correct / len(abstainable) if abstainable else 0.0
        return {
            "chunk_size": chunk_size,
            "overlap": chunk_overlap,
            "k": k,
            "threshold": threshold,
            "chunks": len(chunks),
            "hit_rate": hit_rate,
            "hits": hits,
            "answerable_total": len(answerable),
            "abstain_accuracy": abstain_acc,
            "abstain_correct": abstain_correct,
            "abstain_total": len(abstainable),
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    questions = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    docs = load_documents(POLICIES_DIR)

    configs = [
        (800, 120, 4, 0.20),
        (800, 120, 4, 0.30),
        (500, 80, 4, 0.30),
        (800, 120, 3, 0.35),
    ]

    print(f"Evaluating {len(questions)} questions across {len(configs)} configurations:\n")
    for chunk_size, overlap, k, threshold in configs:
        res = evaluate_config(questions, docs, chunk_size, overlap, k, threshold)
        print(
            f"chunk_size={res['chunk_size']} overlap={res['overlap']} k={res['k']} "
            f"threshold={res['threshold']:.2f} (chunks={res['chunks']}) -> "
            f"hit_rate={res['hits']}/{res['answerable_total']} ({res['hit_rate']*100:.1f}%), "
            f"abstain_accuracy={res['abstain_correct']}/{res['abstain_total']} ({res['abstain_accuracy']*100:.1f}%)"
        )


if __name__ == "__main__":
    main()
