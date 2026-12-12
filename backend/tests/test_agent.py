import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.agent.graph as agent_graph
from app.agent.nodes import IntentClassification, LeaveDetailsExtraction
from app.config import get_settings
from app.db import AuditLog, Base, LeaveBalance, LeaveRequest, User, get_db
from app.main import app
from app.security import hash_password


class FakeStructuredRunnable:
    def __init__(self, schema):
        self.schema = schema

    def invoke(self, messages):
        txt = str(messages[-1].content).lower()
        if self.schema is IntentClassification:
            if "balance" in txt:
                return IntentClassification(intent="balance")
            if "leave" in txt or "2026-" in txt:
                return IntentClassification(intent="leave")
            return IntentClassification(intent="policy")

        if "2026-12-20 to 2026-12-21" in txt:
            return LeaveDetailsExtraction(
                leave_type="casual", start_date="2026-12-20", end_date="2026-12-21"
            )
        if "2026-12-22 to 2026-12-23" in txt:
            return LeaveDetailsExtraction(
                leave_type="casual", start_date="2026-12-22", end_date="2026-12-23"
            )
        return LeaveDetailsExtraction()


class FakeLLM:
    def with_structured_output(self, schema):
        return FakeStructuredRunnable(schema)

    def invoke(self, _messages):
        return SimpleNamespace(content="Employees receive 12 days of casual leave.")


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
    test_graph = agent_graph.build_graph(llm=FakeLLM(), checkpointer=checkpointer)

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


def test_no_submit_before_confirm_and_cancel_submits_nothing(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    Session = env["Session"]

    r1 = client.post(
        "/api/chat",
        headers=emp_h,
        json={"message": "I want leave", "thread_id": "t-cancel"},
    )
    assert r1.status_code == 200
    assert r1.json()["pending_action"] is None

    r2 = client.post(
        "/api/chat",
        headers=emp_h,
        json={
            "message": "Casual leave from 2026-12-20 to 2026-12-21",
            "thread_id": "t-cancel",
        },
    )
    assert r2.status_code == 200
    assert r2.json()["pending_action"]["days"] == 2

    with Session() as db:
        assert db.query(LeaveRequest).count() == 0

    r3 = client.post(
        "/api/chat/confirm",
        headers=emp_h,
        json={"thread_id": "t-cancel", "approved": False},
    )
    assert r3.status_code == 200
    assert "cancelled" in r3.json()["answer"].lower()

    with Session() as db:
        assert db.query(LeaveRequest).count() == 0


def test_double_confirm_submits_once(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    Session = env["Session"]

    r1 = client.post(
        "/api/chat",
        headers=emp_h,
        json={
            "message": "Casual leave from 2026-12-22 to 2026-12-23",
            "thread_id": "t-double",
        },
    )
    assert r1.status_code == 200
    assert r1.json()["pending_action"]["days"] == 2

    c1 = client.post(
        "/api/chat/confirm",
        headers=emp_h,
        json={"thread_id": "t-double", "approved": True},
    )
    c2 = client.post(
        "/api/chat/confirm",
        headers=emp_h,
        json={"thread_id": "t-double", "approved": True},
    )
    assert c1.status_code == 200
    assert c2.status_code == 200

    with Session() as db:
        rows = db.query(LeaveRequest).all()
        assert len(rows) == 1
        assert rows[0].status == "pending"
        assert rows[0].days == 2


def test_other_user_thread_rejected(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    mgr_h = env["mgr_headers"]

    r1 = client.post(
        "/api/chat",
        headers=emp_h,
        json={"message": "I want leave", "thread_id": "private-thread"},
    )
    assert r1.status_code == 200

    r2 = client.post(
        "/api/chat",
        headers=mgr_h,
        json={"message": "Hello", "thread_id": "private-thread"},
    )
    assert r2.status_code == 403

    r3 = client.post(
        "/api/chat/confirm",
        headers=mgr_h,
        json={"thread_id": "private-thread", "approved": True},
    )
    assert r3.status_code == 403


def test_employee_gets_403_and_manager_cannot_decide_twice(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    mgr_h = env["mgr_headers"]
    Session = env["Session"]

    assert client.get("/api/manager/requests", headers=emp_h).status_code == 403
    assert (
        client.post(
            "/api/manager/requests/1/decision",
            headers=emp_h,
            json={"decision": "approve"},
        ).status_code
        == 403
    )

    client.post(
        "/api/chat",
        headers=emp_h,
        json={
            "message": "Casual leave from 2026-12-20 to 2026-12-21",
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

    dec1 = client.post(
        f"/api/manager/requests/{req_id}/decision",
        headers=mgr_h,
        json={"decision": "approve"},
    )
    assert dec1.status_code == 200
    assert dec1.json()["status"] == "approved"

    dec2 = client.post(
        f"/api/manager/requests/{req_id}/decision",
        headers=mgr_h,
        json={"decision": "reject"},
    )
    assert dec2.status_code == 409

    with Session() as db:
        bal = (
            db.query(LeaveBalance)
            .filter(LeaveBalance.user_id == 1, LeaveBalance.leave_type == "casual")
            .first()
        )
        assert bal.balance_days == 10
        assert (
            db.query(AuditLog)
            .filter(AuditLog.action == "manager_approve_leave")
            .count()
            == 1
        )
