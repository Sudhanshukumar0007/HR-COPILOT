# Enterprise HR Copilot

An enterprise HR Copilot that combines role-filtered, evidence-grounded RAG with a Groq-powered tool-calling agent. It answers HR policy questions with sources, collects leave details through secure forms, plans around balances/overlaps/holidays, requires confirmation before writes, supports manager approvals and employee administration, records audit events, and notifies employees about decisions.

## Architecture

```text
React (Vite) ──► FastAPI (/api) ──► LangGraph StateGraph (SQLite Checkpointer)
                                         │
         ┌───────────────────────────────┼───────────────────────────────┐
         ▼                               ▼                               ▼
   RAG Pipeline                   Mock HR Tools                  Manager Approval API
(Chroma + Gemini +           (SQLite: LeaveBalance,              (RBAC 403 / Single-Tx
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
- `PYTHON_VERSION` (`3.11.11` for the deployment environment)
- `GEMINI_API_KEY` for the required Gemini embedding service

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

## Deployment

The backend is configured for Render and the frontend for Vercel.

### Render backend

1. Create the web service from `render.yaml` or connect the repository and set the root directory to `backend`.
2. Set `GROQ_API_KEY`, `FRONTEND_ORIGIN`, and `PYTHON_VERSION=3.11.11` in Render environment variables. Render generates `JWT_SECRET`; do not commit secrets.
3. Set `DATABASE_URL` to Supabase's **Session Pooler** connection string from `Connect` → `Session Pooler`, with SSL enabled. Use the pooler host (`...pooler.supabase.com`), not the direct `db.<project-ref>.supabase.co` host, because Render Free may not have IPv6 connectivity. Do not put the URL in `render.yaml` or Git.
4. Keep the persistent disk enabled for Chroma data under `backend/data/chroma_db`.
5. After the first deploy, run the one-time commands from the backend service shell: `python -m scripts.ingest` and `python -m scripts.seed`.

For Render's 512 MB instance, `render.yaml` selects Gemini embeddings with `GEMINI_EMBEDDING_MODEL=gemini-embedding-001` and `GEMINI_EMBEDDING_DIMENSIONS=768`. Add `GEMINI_API_KEY` as a Render secret. Gemini is the only embedding implementation; the project no longer installs or loads a local Torch/sentence-transformer model. Run ingestion once after setting the key, then keep the persistent disk enabled so later deploys reuse `backend/data/chroma_db`. If the embedding model or dimensions change, rebuild the Chroma index because vector spaces are incompatible.

### Vercel frontend

1. Import the repository into Vercel and set the project root directory to `frontend`.
2. Set `VITE_API_URL` to the Render API origin, for example `https://hr-copilot-api.onrender.com/api`.
3. Set the Render `FRONTEND_ORIGIN` to the deployed Vercel origin, then redeploy the backend if needed.

The GitHub Actions workflow in `.github/workflows/ci.yml` runs backend tests and the frontend production build on pushes and pull requests targeting `main`. SQLite remains the default for local development and isolated tests; production uses the Supabase URL supplied to Render.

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

Historical local MiniLM baseline (not a Gemini evaluation):
- `chunk_size=800, overlap=120, k=4, threshold=0.30` (11 chunks): **18/18 (100.0%)** retrieval hit rate, **4/4 (100.0%)** abstain accuracy.

The current automated verification suite passes all 20 backend tests. A live Gemini evaluation requires a configured `GEMINI_API_KEY` and is not run in CI.

## Demo Walkthrough

See [docs/DEMO.md](docs/DEMO.md) for the step-by-step live demo script.

### Demo video

Watch the [demo video on Google Drive](https://drive.google.com/file/d/1-VE8bkUlkVf86U7_wHXyW0Bu4vh-JBR2/view?usp=sharing). The original `Agentic_ai_ese_demo.mp4` remains local and is not committed because it is approximately 461 MB.

See [audit.md](audit.md) for the latest project audit and follow-up recommendations.

## Limitations (Prototype)
- Uses a mock SQLite HR database and made-up sample policy documents (`data/policies/`).
- Demo seed accounts (`alice` / `bob`) are intended strictly for local demonstration.
- Single-server SQLite checkpointing and synchronous request handling without streaming responses.
