# Enterprise HR Copilot — Demo Script

## Prerequisites
1. Ensure `backend/.env` is configured (`AWS_BEARER_TOKEN_BEDROCK`, `AWS_REGION`, `BEDROCK_MODEL_ID`, `JWT_SECRET`).
2. Index policies and seed demo users from `backend/`:
   ```bash
   python -m scripts.ingest
   python -m scripts.seed
   ```
3. Start the backend and frontend in separate terminals:
   ```bash
   cd backend && .venv\Scripts\uvicorn app.main:app --reload
   cd frontend && npm run dev
   ```
4. Open `http://localhost:5173` and verify `Backend: online` in the header.

Demo accounts (made-up prototype data from `backend/scripts/seed.py`):
- Employee: `alice` / `alice-demo-password`
- Manager: `bob` / `bob-demo-password`

---

## Demo Flow

### 1. Employee Login & Policy Question (Grounded RAG + Citations)
1. Sign in as `alice`.
2. Ask: **"How many days of casual leave do employees get, and how far in advance must I apply?"**
3. Expected:
   - Grounded answer stating **12 days per year**, apply at least **2 days in advance**, no carry-forward.
   - `Sources` shows `leave_policy.md — Casual Leave`.

### 2. Role-Based Access Block (Employee Cannot See Manager Docs)
1. Still signed in as `alice`, ask: **"What team coverage threshold must managers maintain before approving leave?"**
2. Expected:
   - Abstains (`I could not find this in the HR policy documents.`) or answers only from employee-accessible policies — `manager_guidelines.md` is **never** retrieved or cited.
   - Calling `GET /api/manager/requests` with Alice's token returns `403 Forbidden`.

### 3. Off-Topic Question Abstention
1. Ask: **"How do I bake sourdough bread at home?"**
2. Expected:
   - Immediate abstention: `I could not find this in the HR policy documents.` with no sources (and without invoking the LLM).

### 4. Multi-Turn Leave Workflow with Explicit Confirmation
1. Ask: **"I want leave"**
   - Expected: Assistant asks for missing `leave type (casual, sick, or annual)`, `start date (YYYY-MM-DD)`, and `end date (YYYY-MM-DD)`.
2. Reply: **"Casual leave from 2026-12-20 to 2026-12-21"**
   - Expected: LangGraph pauses at `interrupt()` and displays the **ConfirmCard** (`casual`, `2026-12-20 to 2026-12-21`, `2 days`, `Remaining balance: 12 day(s)`). Nothing is written to the database yet.
3. Click **Confirm** (buttons disable immediately after click; double-confirming submits at most once via idempotency key).
   - Expected: Assistant confirms leave request submitted with status `pending`.
4. Ask: **"Check my leave balance"**
   - Expected: Lists current balances (`Casual: 12`, `Sick: 10`, `Annual: 15`) and shows the `pending` leave request.

### 5. Manager Login, Policy Access, and Approval
1. Click **Logout** and sign in as `bob` (`manager`).
2. Expected: **Manager Approvals** dashboard opens automatically showing Alice's `pending` 2-day casual leave request.
3. Click **Approve**.
   - Expected: Request moves out of the pending list; Alice's casual leave balance is deducted to `10` days inside one DB transaction and an audit row is recorded.
4. Click **Open Chat** and ask: **"What team coverage threshold must managers maintain before approving leave?"**
   - Expected: Bob sees the answer (`60%` team coverage) with `manager_guidelines.md — Leave Approval` cited.
