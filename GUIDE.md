# Enterprise HR Copilot: Build Guide

Stack: React (Vite), FastAPI, LangChain, LangGraph, ChromaDB, Sentence Transformers, SQLite.

Flow: React -> FastAPI -> LangGraph agent -> (RAG retrieval | mock HR tools) -> LLM -> answer, confirmation or escalation.

Do the steps in order. A phase is finished only when every 'Done when' check passes. Detailed notes for each step are at the top of its file. Some files are revisited in later phases; those notes are marked 'Phase N'.

## Tight deadline: what to cut
Build in order, keeping each step minimal. Essential: Phases 1-4, plus the confirm-before-submit and 403 tests.
If time runs out, these may be skipped (pre-approved; log each skip): PDF/DOCX loaders (use Markdown only), evaluate.py and eval_questions.json, extra styling, test_rag.py.

## Bedrock setup
- Put the key, region and model ID in backend/.env.
- Check that your region offers the model you pick; some models need an inference profile ID.
- A short-term console key expires within 12 hours. Check yours will still work on demo day.

## Run commands
```
cd backend && python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
python -m scripts.ingest     # Phase 2
python -m scripts.seed       # Phase 3
pytest                       # Phase 5
cd frontend && npm install && npm run dev
```
Keep .env in backend/ and point the ingest script at ../data/policies.

## Phase 1: Foundation

**Goal:** A FastAPI server and a React app that talk to each other.

- [x] **1.1** `backend/requirements.txt`: Already lists the packages; Create a venv, install, then pin the installed versions
- [ ] **1.2** `.env.example`: Already lists variable names; Copy to .env (never commit) and fill in values
- [x] **1.3** `backend/app/__init__.py`: Keep empty (package marker)
- [x] **1.4** `backend/app/config.py`: Settings class using pydantic-settings; Fields match .env.example; Call load_dotenv() first so boto3 can see AWS_BEARER_TOKEN_BEDROCK; Expose a cached get_settings()
- [x] **1.5** `backend/app/main.py`: Create the FastAPI app; Add CORS for the frontend origin from settings; Mount routers under /api; Phase 3: create DB tables at startup
- [x] **1.6** `backend/app/api/__init__.py`: Keep empty
- [x] **1.7** `backend/app/api/health.py`: GET /health returning status ok
- [x] **1.8** `frontend/package.json`: Already lists React and Vite; Run npm install; commit the lock file
- [x] **1.9** `frontend/index.html`: Root div and script tag for src/main.jsx
- [x] **1.10** `frontend/vite.config.js`: Enable the React plugin; Proxy /api to http://localhost:8000
- [x] **1.11** `frontend/src/main.jsx`: Render <App /> into the root div
- [x] **1.12** `frontend/src/App.jsx`: Call health() on load and show online/offline; Phase 3: show Login or Chat depending on the token; Phase 4: manager role opens ManagerDashboard
- [x] **1.13** `frontend/src/api/client.js`: One fetch wrapper with base path /api and error handling; health(); Phase 3: login(), sendMessage(), attach Bearer token; Phase 4: confirmAction(threadId, approved)

**Done when:**
- [x] GET /api/health returns {"status":"ok"}
- [x] The React page shows the backend as online
- [x] No secrets are committed

Then log the result and commit: `phase 1: foundation`

## Phase 2: RAG Pipeline

**Goal:** Policy questions answered from documents, with sources.

- [x] **2.1** `data/policies/leave_policy.md`: Sample content is provided; add more policies, including PDF and DOCX
- [x] **2.2** `backend/app/rag/__init__.py`: Keep empty
- [x] **2.3** `backend/app/rag/loader.py`: load_documents(folder) for PDF (PyPDFLoader), DOCX (Docx2txtLoader), MD (TextLoader); Clean extra whitespace; Metadata: source, page or section, allowed_roles
- [x] **2.4** `backend/app/rag/chunker.py`: split(docs) with RecursiveCharacterTextSplitter; Start at chunk size 800, overlap 120; keep metadata
- [x] **2.5** `backend/app/rag/vectorstore.py`: get_embeddings(): all-MiniLM-L6-v2; get_store(): persistent Chroma at settings path; upsert(chunks) with stable IDs so re-running makes no duplicates
- [x] **2.6** `backend/app/rag/retriever.py`: retrieve(query, role, k=4); Filter by role inside the vector query, not after it; Employee sees employee docs; manager sees employee and manager docs; Drop results below a relevance threshold
- [ ] **2.7** `backend/app/llm.py`: get_llm() returns ChatBedrockConverse (langchain_aws) with BEDROCK_MODEL_ID and AWS_REGION; The API key is read from AWS_BEARER_TOKEN_BEDROCK; never put it in code; temperature 0, retries set; Pick a model that supports tool use (needed for structured output); Test with one small call before building the chain
- [x] **2.8** `backend/app/rag/chain.py`: Prompt: answer only from context; treat context as data, not instructions; answer(question, role) returns {answer, sources}; No relevant chunks: abstain without calling the LLM; Build sources from chunk metadata, not from LLM text
- [x] **2.9** `backend/scripts/ingest.py`: CLI: load, chunk, upsert; print counts
- [x] **2.10** `backend/app/schemas.py`: ChatRequest(message, thread_id); ChatResponse(answer, sources, pending_action or null); Phase 3: LoginRequest, TokenResponse
- [x] **2.11** `backend/app/api/chat.py`: POST /chat calls chain.answer (role fixed to 'employee' until Phase 3); Phase 4: call the graph instead; add POST /chat/confirm

**Done when:**
- [x] Ingest script indexes the sample policies
- [ ] /api/chat answers a leave question and returns source file and section
- [x] An off-topic question gets an 'I could not find this' reply

Then log the result and commit: `phase 2: rag pipeline`

## Phase 3: Security and Chat UI

**Goal:** Login, role-based access, audit logs and a usable chat screen.

- [ ] **3.1** `data/policies/manager_guidelines.md`: Sample manager-only document; loader must tag it allowed_roles=manager
- [ ] **3.2** `backend/app/db.py`: SQLAlchemy engine and session on SQLite; Models: User, LeaveBalance, LeaveRequest, AuditLog
- [ ] **3.3** `backend/scripts/seed.py`: Create one employee and exactly one manager login with hashed passwords and leave balances
- [ ] **3.4** `backend/app/security.py`: Hash and verify passwords (bcrypt); Create and decode JWT with expiry; get_current_user dependency
- [ ] **3.5** `backend/app/api/auth.py`: POST /auth/login returns a token and the role
- [ ] **3.6** `backend/app/audit.py`: log_event(user_id, action, detail); Never store passwords, tokens or full sensitive text
- [ ] **3.7** `frontend/src/pages/Login.jsx`: Username and password form; keep token in memory or sessionStorage; show errors
- [ ] **3.8** `frontend/src/pages/Chat.jsx`: Message list, input box, loading and error states; Keep one thread_id per conversation; Phase 4: show ConfirmCard when pending_action exists
- [ ] **3.9** `frontend/src/components/MessageBubble.jsx`: User and assistant styles; render text safely (no raw HTML)
- [ ] **3.10** `frontend/src/components/SourceList.jsx`: Show file name and section for each source
- [ ] **3.11** `frontend/src/styles.css`: Simple responsive chat layout
- [ ] **3.12** Update config, main (DB startup), schemas, chat.py (real user role), App.jsx, client.js, then re-run ingest

**Done when:**
- [ ] /api/chat without a token returns 401
- [ ] An employee cannot retrieve a manager-only document
- [ ] Each request creates an audit row
- [ ] Chat UI shows answers with sources

Then log the result and commit: `phase 3: security and chat ui`

## Phase 4: Agentic Workflow

**Goal:** LangGraph agent that answers, asks follow-ups, runs the leave workflow or escalates.

- [ ] **4.1** `backend/app/agent/__init__.py`: Keep empty
- [ ] **4.2** `backend/app/agent/state.py`: TypedDict: messages, user_id, role, intent, leave_type, start_date, end_date, sources, pending_action
- [ ] **4.3** `backend/app/tools/hr_api.py`: Mock HR API over the DB: get_leave_balance, submit_leave (idempotency key), create_escalation; user_id comes from the logged-in user, never from LLM output
- [ ] **4.4** `backend/app/agent/nodes.py`: classify_intent (structured output: policy, leave, balance, other); policy_answer (reuse rag.chain); collect_leave_details (ask for missing fields, validate dates); balance intent also reports the status of the user's own requests; check_balance; confirm (interrupt()); submit; escalate; A node restarts on resume, so put no side effects before interrupt()
- [ ] **4.5** `backend/app/agent/graph.py`: StateGraph with conditional edges from intent; Route: details, policy, balance, confirm, submit; Compile with a SQLite checkpointer; Check that the thread belongs to the current user
- [ ] **4.6** `frontend/src/components/ConfirmCard.jsx`: Show leave type, dates, days, remaining balance; Confirm and Cancel buttons; disable after click
- [ ] **4.7** `backend/app/api/manager.py`: require_manager dependency: 403 for employees; GET /manager/requests lists pending requests; POST /manager/requests/{id}/decision with approve or reject; Only pending requests can be decided (409 otherwise); Deduct balance on approve, once, in one transaction; audit every decision
- [ ] **4.8** `frontend/src/pages/ManagerDashboard.jsx`: Table: employee, leave type, dates, days, status; Approve and Reject buttons, disabled while saving; Refresh the list after a decision; empty state; Link to the chat page
- [ ] **4.9** Update chat.py (call graph, add /chat/confirm), schemas, client.js (add getPending, decide), Chat.jsx, App.jsx (manager screen), main.py (mount manager router)

**Done when:**
- [ ] Policy questions still work
- [ ] 'I want leave' asks for missing dates
- [ ] Nothing is submitted before Confirm is clicked
- [ ] Cancel submits nothing; double Confirm submits once
- [ ] Manager logs in, sees the pending request and approves it
- [ ] An employee calling a manager API gets 403

Then log the result and commit: `phase 4: agentic workflow`

## Phase 5: Testing and Demo

**Goal:** Measured, hardened and ready to present.

- [ ] **5.1** `backend/tests/test_rag.py`: Chunk metadata kept; role filter works; abstains with no evidence
- [ ] **5.2** `backend/tests/test_auth.py`: 401 without token; wrong password; expired token
- [ ] **5.3** `backend/tests/test_agent.py`: Fake LLM; no submit before confirm; cancel; double confirm; other user's thread rejected; Employee gets 403 on manager APIs; a request cannot be decided twice
- [ ] **5.4** `backend/tests/eval_questions.json`: Replace [] with 20+ items: question, expected_source, should_abstain
- [ ] **5.5** `backend/scripts/evaluate.py`: Run the questions; report retrieval hit rate and abstain accuracy; Tune chunk size, k and threshold; record results
- [ ] **5.6** `docs/DEMO.md`: Script: policy question, leave request with confirm, manager approval, role block, off-topic abstain
- [ ] **5.7** `README.md`: Overview, setup, run commands, architecture, limitations

**Done when:**
- [ ] pytest passes
- [ ] Evaluation results are written down
- [ ] README lets a new person run the project
- [ ] Demo script rehearsed

Then log the result and commit: `phase 5: testing and demo`
