# Enterprise HR Copilot

An enterprise HR Copilot that combines role-filtered, evidence-grounded RAG with a Groq-powered tool-calling agent. It answers HR policy questions with sources, collects leave details through secure forms, plans around balances/overlaps/holidays, requires confirmation before writes, supports manager approvals and employee administration, records audit events, and notifies employees about decisions.

## Architecture

```text
React (Vite) ──► FastAPI (/api) ──► LangGraph StateGraph (SQLite Checkpointer)
                                         │
         ┌───────────────────────────────┼───────────────────────────────┐
         ▼                               ▼                               ▼
   RAG Pipeline                   Mock HR Tools                  Manager Approval API
(Chroma + MiniLM +           (SQLite: LeaveBalance,             (RBAC 403 / Single-Tx
    Groq LLM)                 LeaveRequest, AuditLog)            Balance Deduction)
```

Key design guarantees:
- **Role-based retrieval**: `allowed_roles` metadata is filtered inside the ChromaDB vector query (`employee` vs `manager`).
- **Evidence-only answers & abstention**: If no chunks pass the cosine relevance threshold (`0.30`), the RAG chain abstains immediately without calling the LLM; source citations are built strictly from chunk metadata.
- **Explicit human-in-the-loop confirmation**: Leave submissions pause at LangGraph `interrupt()` and require explicit `POST /api/chat/confirm` approval. Idempotency keys prevent duplicate submissions.
- **Server-derived identity**: `user_id` and `role` come exclusively from the verified JWT and database, never from the LLM or request body. Conversation threads are bound to their owner.
- **Audit trail**: Logins, chat turns, confirmations, submissions, escalations, and manager decisions are recorded in `audit_logs` with secret/token redaction.
- **Agent workflow**: Interactive forms collect missing leave details, planning checks report balance/overlap/holiday guidance, and a bounded tool loop executes reads and confirmed writes.

- **Manager controls**: Managers can review requests with non-binding balance/overlap suggestions and manage employee accounts and leave balances.
- **Notifications**: Employees see approved or rejected leave decisions, including manager remarks, on their next login.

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
- `GROQ_API_KEY`
- `GROQ_MODEL_ID` (default: `openai/gpt-oss-120b`)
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

See [audit.md](audit.md) for the latest project audit and follow-up recommendations.

## Limitations (Prototype)
- Uses a mock SQLite HR database and made-up sample policy documents (`data/policies/`).
- Demo seed accounts (`alice` / `bob`) are intended strictly for local demonstration.
- Single-server SQLite checkpointing and synchronous request handling without streaming responses.
