from datetime import date, timedelta
import sqlite3

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.agent.graph as agent_graph
from app.agent.nodes import _calendar_reference
from app.agent.tools import (
    build_employee_tools,
    build_manager_tools,
    build_tools_for_user,
    tool_schemas_exclude_identity,
)
from app.config import get_settings
from app.db import AuditLog, Base, LeaveBalance, LeaveRequest, User, get_db
from app.main import app
from app.security import hash_password
from app.tools.hr_api import calculate_leave_days, validate_leave_dates, validate_reason

FUTURE_MON = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7)
if (FUTURE_MON - date.today()).days < 2:
    FUTURE_MON += timedelta(days=7)
FUTURE_TUE = FUTURE_MON + timedelta(days=1)
FUTURE_WED = FUTURE_MON + timedelta(days=2)
FUTURE_THU = FUTURE_MON + timedelta(days=3)

RANGE_1 = f"{FUTURE_MON.isoformat()} to {FUTURE_TUE.isoformat()}"
RANGE_2 = f"{FUTURE_WED.isoformat()} to {FUTURE_THU.isoformat()}"


class FakeToolModel:
    """Deterministic tool-calling fake LLM for Phase 7 agent tests."""

    def __init__(self, loop_forever: bool = False):
        self.loop_forever = loop_forever
        self.tools = []

    def bind_tools(self, tools):
        clone = FakeToolModel(loop_forever=self.loop_forever)
        clone.tools = tools
        return clone

    def invoke(self, messages):
        if self.loop_forever:
            if self.tools:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {"id": f"tc-loop-{len(messages)}", "name": "get_leave_balance", "args": {}}
                    ],
                )
            return AIMessage(content="Stopped at tool limit.")

        last = messages[-1]
        if isinstance(last, ToolMessage):
            # Summarize read tool results
            return AIMessage(content=f"Tool result: {last.content}")

        text = str(getattr(last, "content", "")).lower()

        if "apply casual leave for me" in text or text == "i want leave":
            leave_type = "casual" if "casual" in text else None
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc-apply-incomplete",
                        "name": "apply_leave",
                        "args": {"leave_type": leave_type},
                    }
                ],
            )

        if RANGE_1.lower() in text:
            reason = (
                "Attending a family event out of town"
                if "family event" in text
                else None
            )
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc-apply-1",
                        "name": "apply_leave",
                        "args": {
                            "leave_type": "casual",
                            "start_date": FUTURE_MON.isoformat(),
                            "end_date": FUTURE_TUE.isoformat(),
                            "reason": reason,
                        },
                    }
                ],
            )

        if RANGE_2.lower() in text:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc-apply-2",
                        "name": "apply_leave",
                        "args": {
                            "leave_type": "casual",
                            "start_date": FUTURE_WED.isoformat(),
                            "end_date": FUTURE_THU.isoformat(),
                            "reason": "Personal errand requiring two days off",
                        },
                    }
                ],
            )

        if "cancel request #1" in text:
            return AIMessage(
                content="",
                tool_calls=[
                    {"id": "tc-cancel-1", "name": "cancel_leave", "args": {"request_id": 1}}
                ],
            )

        if "balance" in text:
            return AIMessage(
                content="",
                tool_calls=[
                    {"id": "tc-req", "name": "list_my_requests", "args": {}}
                ],
            )

        if "approve pending" in text:
            return AIMessage(
                content="Please open the Manager Dashboard to review and approve pending requests."
            )

        if "approve request #1" in text:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc-decide-1",
                        "name": "decide_leave",
                        "args": {"request_id": 1, "decision": "approve", "remark": "Looks good"},
                    }
                ],
            )

        if "add new employee" in text:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc-add-emp",
                        "name": "add_employee",
                        "args": {"username": "priya", "full_name": "Priya Rao"},
                    }
                ],
            )

        if "deactivate priya" in text:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc-deact-priya",
                        "name": "deactivate_employee",
                        "args": {"username": "priya"},
                    }
                ],
            )

        if "try manager tool" in text:
            return AIMessage(
                content="",
                tool_calls=[{"id": "tc-unauth-mgr", "name": "list_pending", "args": {}}],
            )

        return AIMessage(content="How can I help with HR policies or leave?")


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "pytest-jwt-secret-key-at-least-32-bytes")
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    with TestingSession() as db:
        emp = User(
            username="alice",
            password_hash=hash_password("emp-pass"),
            role="employee",
            full_name="Alice Patel",
        )
        mgr = User(
            username="bob",
            password_hash=hash_password("mgr-pass"),
            role="manager",
            full_name="Bob Chen",
        )
        db.add_all([emp, mgr])
        db.flush()
        db.add(LeaveBalance(user_id=emp.id, leave_type="casual", balance_days=12))
        db.commit()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    ckpt_conn = sqlite3.connect(":memory:", check_same_thread=False)
    checkpointer = SqliteSaver(ckpt_conn)
    test_graph = agent_graph.build_graph(llm=FakeToolModel(), checkpointer=checkpointer)

    orig_get_graph = agent_graph.get_graph
    agent_graph.get_graph = lambda: test_graph
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)
    emp_tok = client.post(
        "/api/auth/login", json={"username": "alice", "password": "emp-pass"}
    ).json()["access_token"]
    mgr_tok = client.post(
        "/api/auth/login", json={"username": "bob", "password": "mgr-pass"}
    ).json()["access_token"]

    try:
        yield {
            "client": client,
            "Session": TestingSession,
            "emp_headers": {"Authorization": f"Bearer {emp_tok}"},
            "mgr_headers": {"Authorization": f"Bearer {mgr_tok}"},
        }
    finally:
        agent_graph.get_graph = orig_get_graph
        app.dependency_overrides.clear()
        ckpt_conn.close()
        get_settings.cache_clear()


def test_tool_schemas_never_expose_identity():
    tools = build_employee_tools(user_id=1, role="employee")
    assert len(tools) == 6
    assert tool_schemas_exclude_identity(tools)


def test_apply_leave_opens_prefilled_form_validates_and_confirms(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    Session = env["Session"]

    # 1. Incomplete request opens prefilled form
    r1 = client.post(
        "/api/chat",
        headers=emp_h,
        json={"message": "apply casual leave for me", "thread_id": "t-form"},
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["pending_action"] is None
    assert body1["ui"]["type"] == "form"
    assert body1["ui"]["action"] == "apply_leave"
    assert body1["ui"]["prefill"]["leave_type"] == "casual"

    # 2. Invalid form submission (short reason) keeps form open with server error
    r_bad = client.post(
        "/api/chat/form",
        headers=emp_h,
        json={
            "thread_id": "t-form",
            "action": "apply_leave",
            "values": {
                "leave_type": "casual",
                "start_date": FUTURE_MON.isoformat(),
                "end_date": FUTURE_TUE.isoformat(),
                "reason": "short",
            },
        },
    )
    assert r_bad.status_code == 200
    assert r_bad.json()["ui"]["type"] == "form"
    assert "10 and 300" in r_bad.json()["ui"]["error"]
    assert r_bad.json()["pending_action"] is None

    # 3. Valid form submission -> shows ConfirmCard, still 0 DB rows
    r_ok = client.post(
        "/api/chat/form",
        headers=emp_h,
        json={
            "thread_id": "t-form",
            "action": "apply_leave",
            "values": {
                "leave_type": "casual",
                "start_date": FUTURE_MON.isoformat(),
                "end_date": FUTURE_TUE.isoformat(),
                "reason": "Attending a family wedding out of town",
            },
        },
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["ui"] is None
    assert r_ok.json()["pending_action"]["days"] == 2
    with Session() as db:
        assert db.query(LeaveRequest).count() == 0

    # 4. Confirm -> creates exactly 1 pending row; double confirm submits once
    c1 = client.post(
        "/api/chat/confirm",
        headers=emp_h,
        json={"thread_id": "t-form", "approved": True},
    )
    c2 = client.post(
        "/api/chat/confirm",
        headers=emp_h,
        json={"thread_id": "t-form", "approved": True},
    )
    assert c1.status_code == 200
    assert c2.status_code == 200
    assert c1.json()["verification_status"] is None
    assert "submitted" in c1.json()["answer"].lower()
    with Session() as db:
        assert db.query(LeaveRequest).count() == 1


def test_new_chat_message_cancels_open_form(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    Session = env["Session"]

    r1 = client.post(
        "/api/chat",
        headers=emp_h,
        json={"message": "apply casual leave for me", "thread_id": "t-abandon"},
    )
    assert r1.json()["ui"]["type"] == "form"

    # Sending a new chat message cancels the open form and processes the new message
    r2 = client.post(
        "/api/chat",
        headers=emp_h,
        json={"message": "what's my balance", "thread_id": "t-abandon"},
    )
    assert r2.status_code == 200
    assert r2.json()["ui"] is None
    assert r2.json()["pending_action"] is None
    assert "requests" in r2.json()["answer"].lower()
    with Session() as db:
        assert db.query(LeaveRequest).count() == 0


def test_cancel_action_and_cancel_leave_tool(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    Session = env["Session"]

    # Complete request -> Cancel on ConfirmCard submits nothing
    r1 = client.post(
        "/api/chat",
        headers=emp_h,
        json={
            "message": f"Casual leave from {RANGE_2} for personal errand requiring two days off",
            "thread_id": "t-cancel-card",
        },
    )
    assert r1.json()["pending_action"]["days"] == 2
    r_cancel = client.post(
        "/api/chat/confirm",
        headers=emp_h,
        json={"thread_id": "t-cancel-card", "approved": False},
    )
    assert "cancelled" in r_cancel.json()["answer"].lower()
    with Session() as db:
        assert db.query(LeaveRequest).count() == 0

    # Submit a request, then cancel it via cancel_leave tool + confirm
    client.post(
        "/api/chat",
        headers=emp_h,
        json={
            "message": f"Casual leave from {RANGE_2} for personal errand requiring two days off",
            "thread_id": "t-cancel-tool",
        },
    )
    client.post(
        "/api/chat/confirm",
        headers=emp_h,
        json={"thread_id": "t-cancel-tool", "approved": True},
    )
    r_req_cancel = client.post(
        "/api/chat",
        headers=emp_h,
        json={"message": "cancel request #1", "thread_id": "t-cancel-tool"},
    )
    assert r_req_cancel.json()["pending_action"]["type"] == "cancel_leave"
    r_done = client.post(
        "/api/chat/confirm",
        headers=emp_h,
        json={"thread_id": "t-cancel-tool", "approved": True},
    )
    assert "cancelled" in r_done.json()["answer"].lower()
    with Session() as db:
        assert db.get(LeaveRequest, 1).status == "cancelled"


def test_tool_loop_limit_capped_at_six():
    ckpt = SqliteSaver(sqlite3.connect(":memory:", check_same_thread=False))
    graph = agent_graph.build_graph(llm=FakeToolModel(loop_forever=True), checkpointer=ckpt)
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:
        db.add(User(username="alice", password_hash="x", role="employee", full_name="Alice"))
        db.commit()
        res = agent_graph.run_chat_turn(
            user_id=1,
            role="employee",
            message="loop",
            thread_id="t-loop",
            graph=graph,
            db=db,
        )
        assert res["answer"] == "Stopped at tool limit."
        snap = graph.get_state({"configurable": {"thread_id": "t-loop"}})
        assert snap.values["tool_calls_count"] == 6


def test_other_user_thread_rejected(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    mgr_h = env["mgr_headers"]

    r1 = client.post(
        "/api/chat",
        headers=emp_h,
        json={"message": "apply casual leave for me", "thread_id": "private-thread"},
    )
    assert r1.status_code == 200

    assert (
        client.post(
            "/api/chat",
            headers=mgr_h,
            json={"message": "Hello", "thread_id": "private-thread"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/chat/form",
            headers=mgr_h,
            json={"thread_id": "private-thread", "cancelled": True},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/chat/confirm",
            headers=mgr_h,
            json={"thread_id": "private-thread", "approved": True},
        ).status_code
        == 403
    )


def test_employee_gets_403_and_manager_reject_requires_remark(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    mgr_h = env["mgr_headers"]
    Session = env["Session"]

    assert client.get("/api/manager/requests", headers=emp_h).status_code == 403

    client.post(
        "/api/chat",
        headers=emp_h,
        json={
            "message": f"Casual leave from {RANGE_1} for attending a family event out of town",
            "thread_id": "t-mgr",
        },
    )
    client.post(
        "/api/chat/confirm",
        headers=emp_h,
        json={"thread_id": "t-mgr", "approved": True},
    )

    pending = client.get("/api/manager/requests", headers=mgr_h).json()
    assert len(pending) == 1
    req_id = pending[0]["id"]

    assert (
        client.post(
            f"/api/manager/requests/{req_id}/decision",
            headers=mgr_h,
            json={"decision": "reject", "remark": "   "},
        ).status_code
        == 422
    )

    dec = client.post(
        f"/api/manager/requests/{req_id}/decision",
        headers=mgr_h,
        json={"decision": "reject", "remark": "Release freeze week"},
    )
    assert dec.status_code == 200
    assert dec.json()["manager_remark"] == "Release freeze week"

    assert (
        client.post(
            f"/api/manager/requests/{req_id}/decision",
            headers=mgr_h,
            json={"decision": "approve", "remark": "Second try"},
        ).status_code
        == 409
    )

    bal = client.post(
        "/api/chat",
        headers=emp_h,
        json={"message": "what's my balance", "thread_id": "t-bal"},
    )
    assert "Release freeze week" in bal.json()["answer"]

    with Session() as db:
        logs = db.query(AuditLog).all()
        assert all("Release freeze week" not in row.detail for row in logs)


def test_manager_approve_prompt_does_not_open_leave_form(env):
    res = env["client"].post(
        "/api/chat",
        headers=env["mgr_headers"],
        json={"message": "approve pending leaves", "thread_id": "t-mgr-chat"},
    )
    assert res.status_code == 200
    assert res.json()["ui"] is None
    assert "manager dashboard" in res.json()["answer"].lower()


def test_calendar_reference_includes_weekday_and_next_monday():
    cal = _calendar_reference(date(2026, 12, 12))
    assert "2026-12-12 (Saturday)" in cal
    assert "2026-12-14 (Monday)" in cal


def test_date_rules_and_reason_validation():
    assert calculate_leave_days("2026-12-21", "2026-12-25") == 4
    with pytest.raises(ValueError, match="no working days"):
        calculate_leave_days("2026-12-19", "2026-12-20")
    with pytest.raises(ValueError, match="2 day"):
        validate_leave_dates(
            "casual", "2026-12-14", "2026-12-14", today=date(2026, 12, 13)
        )
    with pytest.raises(ValueError, match="10 and 300"):
        validate_reason("short")


def test_manager_tools_bound_only_for_manager_and_check_role():
    emp_tools = build_tools_for_user(user_id=1, role="employee")
    mgr_tools = build_tools_for_user(user_id=2, role="manager")
    assert len(emp_tools) == 6
    assert len(mgr_tools) == 10
    assert build_manager_tools(user_id=1, role="employee") == []
    assert tool_schemas_exclude_identity(mgr_tools)


def test_manager_employee_lifecycle_deactivation_and_chat_approval(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    mgr_h = env["mgr_headers"]
    Session = env["Session"]

    # Employee cannot access manager employee APIs or manager chat tools
    assert client.get("/api/manager/employees", headers=emp_h).status_code == 403
    assert (
        client.post(
            "/api/manager/employees",
            headers=emp_h,
            json={"username": "x1", "full_name": "X", "password": "secret123"},
        ).status_code
        == 403
    )
    r_emp_tool = client.post(
        "/api/chat",
        headers=emp_h,
        json={"message": "try manager tool", "thread_id": "t-emp-mgr-tool"},
    )
    assert "denied" in r_emp_tool.json()["answer"].lower() or "tool result" in r_emp_tool.json()["answer"].lower()

    # Manager cannot deactivate self
    mgr_id = [e["id"] for e in client.get("/api/manager/employees", headers=mgr_h).json() if e["username"] == "bob"][0]
    assert client.post(f"/api/manager/employees/{mgr_id}/deactivate", headers=mgr_h).status_code == 400

    # Manager opens add_employee form via chat -> direct REST POST (no password in chat/audit)
    r_add_form = client.post(
        "/api/chat",
        headers=mgr_h,
        json={"message": "add new employee", "thread_id": "t-add-emp"},
    )
    assert r_add_form.json()["ui"]["action"] == "add_employee"
    assert r_add_form.json()["ui"]["direct_submit"] is True

    created = client.post(
        "/api/manager/employees",
        headers=mgr_h,
        json={
            "username": "priya",
            "full_name": "Priya Rao",
            "password": "priya-secret-pw",
            "role": "employee",
            "casual": 10,
            "sick": 10,
            "annual": 15,
        },
    )
    assert created.status_code == 201
    priya_id = created.json()["id"]

    # Close direct form on chat thread
    client.post(
        "/api/chat/form",
        headers=mgr_h,
        json={"thread_id": "t-add-emp", "action": "add_employee", "cancelled": True},
    )

    # New employee logs in and submits a leave request
    priya_tok = client.post(
        "/api/auth/login", json={"username": "priya", "password": "priya-secret-pw"}
    ).json()["access_token"]
    priya_h = {"Authorization": f"Bearer {priya_tok}"}

    client.post(
        "/api/chat",
        headers=priya_h,
        json={
            "message": f"Casual leave from {RANGE_1} for attending a family event out of town",
            "thread_id": "t-priya-1",
        },
    )
    client.post(
        "/api/chat/confirm",
        headers=priya_h,
        json={"thread_id": "t-priya-1", "approved": True},
    )

    # Manager approves request #1 from chat (requires confirmation)
    r_mgr_dec = client.post(
        "/api/chat",
        headers=mgr_h,
        json={"message": "approve request #1", "thread_id": "t-mgr-decide"},
    )
    assert r_mgr_dec.json()["pending_action"]["type"] == "decide_leave"
    r_mgr_conf = client.post(
        "/api/chat/confirm",
        headers=mgr_h,
        json={"thread_id": "t-mgr-decide", "approved": True},
    )
    assert "approved" in r_mgr_conf.json()["answer"].lower()

    # Submit a second pending request for priya, then deactivate priya via chat
    client.post(
        "/api/chat",
        headers=priya_h,
        json={
            "message": f"Casual leave from {RANGE_2} for personal errand requiring two days off",
            "thread_id": "t-priya-2",
        },
    )
    client.post(
        "/api/chat/confirm",
        headers=priya_h,
        json={"thread_id": "t-priya-2", "approved": True},
    )

    r_deact = client.post(
        "/api/chat",
        headers=mgr_h,
        json={"message": "deactivate priya", "thread_id": "t-mgr-deact"},
    )
    assert r_deact.json()["pending_action"]["type"] == "deactivate_employee"
    r_deact_conf = client.post(
        "/api/chat/confirm",
        headers=mgr_h,
        json={"thread_id": "t-mgr-deact", "approved": True},
    )
    assert "deactivated" in r_deact_conf.json()["answer"].lower()

    # Deactivated user cannot log in AND existing token is rejected
    assert (
        client.post(
            "/api/auth/login", json={"username": "priya", "password": "priya-secret-pw"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/chat",
            headers=priya_h,
            json={"message": "what's my balance", "thread_id": "t-priya-3"},
        ).status_code
        == 401
    )

    # Pending request #2 was cancelled, history #1 survived, password never in audit logs
    with Session() as db:
        assert db.get(LeaveRequest, 1).status == "approved"
        assert db.get(LeaveRequest, 2).status == "cancelled"
        assert db.get(User, priya_id).is_active is False
        logs = db.query(AuditLog).all()
        assert all("priya-secret-pw" not in row.detail for row in logs)

    # Manager can reset password and set balances
    assert (
        client.post(
            f"/api/manager/employees/{priya_id}/reset-password",
            headers=mgr_h,
            json={"password": "new-secret-pw"},
        ).status_code
        == 200
    )
    bal_up = client.put(
        f"/api/manager/employees/{priya_id}/balances",
        headers=mgr_h,
        json={"casual": 5, "sick": 8, "annual": 10},
    )
    assert bal_up.status_code == 200
    assert bal_up.json()["balances"]["casual"] == 5
