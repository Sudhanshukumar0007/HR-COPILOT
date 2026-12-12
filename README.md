# Enterprise HR Copilot

An agentic RAG assistant for HR policy Q&A and an explicitly confirmed leave request & manager approval workflow, built with React (Vite), FastAPI, LangChain, LangGraph, ChromaDB, Sentence Transformers, SQLite, and Amazon Bedrock.

## Architecture

```text
React (Vite) ──► FastAPI (/api) ──► LangGraph StateGraph (SQLite Checkpointer)
                                         │
         ┌───────────────────────────────┼───────────────────────────────┐
         ▼                               ▼                               ▼
   RAG Pipeline                   Mock HR Tools                  Manager Approval API
(Chroma + MiniLM +           (SQLite: LeaveBalance,             (RBAC 403 / Single-Tx
 Bedrock Converse)            LeaveRequest, AuditLog)            Balance Deduction)
```

Key design guarantees:
- **Role-based retrieval**: `allowed_roles` metadata is filtered inside the ChromaDB vector query (`employee` vs `manager`).
- **Evidence-only answers & abstention**: If no chunks pass the cosine relevance threshold (`0.30`), the RAG chain abstains immediately without calling the LLM; source citations are built strictly from chunk metadata.
- **Explicit human-in-the-loop confirmation**: Leave submissions pause at LangGraph `interrupt()` and require explicit `POST /api/chat/confirm` approval. Idempotency keys prevent duplicate submissions.
- **Server-derived identity**: `user_id` and `role` come exclusively from the verified JWT and database, never from the LLM or request body. Conversation threads are bound to their owner.
- **Audit trail**: Logins, chat turns, confirmations, submissions, escalations, and manager decisions are recorded in `audit_logs` with secret/token redaction.

## Setup

### 1. Backend
Requires Python 3.10+.

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `backend/.env` and fill in your values:
- `AWS_BEARER_TOKEN_BEDROCK`
- `AWS_REGION` (e.g., `us-east-1`)
- `BEDROCK_MODEL_ID` (a Bedrock model/inference profile supporting tool use)
- `JWT_SECRET` (random secret string)

Index policy documents and seed the prototype users:

```bash
cd backend
python -m scripts.ingest
python -m scripts.seed
```

### 2. Frontend

```bash
cd frontend
npm install
```

## Run Commands

Start the API and web UI in separate terminals:

```bash
# Terminal 1 (from backend/)
uvicorn app.main:app --reload

# Terminal 2 (from frontend/)
npm run dev
```

Open `http://localhost:5173`.

## Testing & Evaluation

Run the automated test suite (uses an isolated in-memory DB and `FakeLLM` for agent tests):

```bash
cd backend
pytest -v
```

Run RAG retrieval evaluation across `backend/tests/eval_questions.json` (22 questions across `.md`, `.pdf`, `.docx`, manager guidelines, and off-topic abstentions):

```bash
cd backend
python -m scripts.evaluate
```

Latest measured evaluation results (`all-MiniLM-L6-v2`, cosine similarity):
- `chunk_size=800, overlap=120, k=4, threshold=0.30` (11 chunks): **18/18 (100.0%)** retrieval hit rate, **4/4 (100.0%)** abstain accuracy.

## Demo Walkthrough

See [docs/DEMO.md](docs/DEMO.md) for the step-by-step live demo script.

## Limitations (Prototype)
- Uses a mock SQLite HR database and made-up sample policy documents (`data/policies/`).
- Demo seed accounts (`alice` / `bob`) are intended strictly for local demonstration.
- Single-server SQLite checkpointing and synchronous request handling without streaming responses.
