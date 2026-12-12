from datetime import date, timedelta
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.agent.graph as agent_graph
from app.agent.nodes import (
    IntentClassification,
    LeaveDetailsExtraction,
    _calendar_reference,
)
from app.config import get_settings
from app.db import AuditLog, Base, LeaveBalance, LeaveRequest, User, get_db
from app.main import app
from app.security import hash_password
from app.tools.hr_api import calculate_leave_days, validate_leave_dates, validate_reason

FUTURE_MON = (date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7))
FUTURE_TUE = FUTURE_MON + timedelta(days=1)
FUTURE_WED = FUTURE_MON + timedelta(days=2)
FUTURE_THU = FUTURE_MON + timedelta(days=3)
# Ensure >= 2 days notice for casual leave
if (FUTURE_MON - date.today()).days < 2:
    FUTURE_MON += timedelta(days=7)
    FUTURE_TUE += timedelta(days=7)
    FUTURE_WED += timedelta(days=7)
    FUTURE_THU += timedelta(days=7)

RANGE_1 = f"{FUTURE_MON.isoformat()} to {FUTURE_TUE.isoformat()}"
RANGE_2 = f"{FUTURE_WED.isoformat()} to {FUTURE_THU.isoformat()}"


class FakeStructuredRunnable:
    def __init__(self, schema):
        self.schema = schema

    def invoke(self, messages):
        sys_txt = str(messages[0].content)
        txt = str(messages[-1].content).lower()
        if self.schema is IntentClassification:
            if "approve pending" in txt:
                return IntentClassification(intent="other")
            if "balance" in txt:
                return IntentClassification(intent="balance")
            if "leave" in txt or "2026-" in txt or "2027-" in txt:
                return IntentClassification(intent="leave")
            return IntentClassification(intent="policy")

        assert "today is " in sys_txt.lower()
        if RANGE_1.lower() in txt:
            return LeaveDetailsExtraction(
                leave_type="casual",
                start_date=FUTURE_MON.isoformat(),
                end_date=FUTURE_TUE.isoformat(),
                reason="Attending a family event out of town"
                if "family event" in txt
                else None,
            )
        if RANGE_2.lower() in txt:
            return LeaveDetailsExtraction(
                leave_type="casual",
                start_date=FUTURE_WED.isoformat(),
                end_date=FUTURE_THU.isoformat(),
                reason="Personal errand requiring two days off"
                if "personal errand" in txt
                else None,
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

    # Without reason, must still clarify and not create pending_action
    r_no_reason = client.post(
        "/api/chat",
        headers=emp_h,
        json={
            "message": f"Casual leave from {RANGE_1}",
            "thread_id": "t-no-reason",
        },
    )
    assert r_no_reason.status_code == 200
    assert r_no_reason.json()["pending_action"] is None
    assert "reason" in r_no_reason.json()["answer"].lower()

    r2 = client.post(
        "/api/chat",
        headers=emp_h,
        json={
            "message": f"Casual leave from {RANGE_1} for attending a family event out of town",
            "thread_id": "t-cancel",
        },
    )
    assert r2.status_code == 200
    pending = r2.json()["pending_action"]
    assert pending["days"] == 2
    assert "family event" in pending["reason"].lower()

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
            "message": f"Casual leave from {RANGE_2} for personal errand requiring two days off",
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
        assert "personal errand" in rows[0].reason.lower()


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
    assert "family event" in pending[0]["reason"].lower()

    dec1 = client.post(
        f"/api/manager/requests/{req_id}/decision",
        headers=mgr_h,
        json={"decision": "approve", "remark": "Approved with coverage"},
    )
    assert dec1.status_code == 200
    assert dec1.json()["status"] == "approved"

    dec2 = client.post(
        f"/api/manager/requests/{req_id}/decision",
        headers=mgr_h,
        json={"decision": "reject", "remark": "Too late"},
    )
    assert dec2.status_code == 409

    with Session() as db:
        bal = (
            db.query(LeaveBalance)
            .filter(LeaveBalance.user_id == 1, LeaveBalance.leave_type == "casual")
            .first()
        )
        assert bal.balance_days == 10
        audit_row = (
            db.query(AuditLog)
            .filter(AuditLog.action == "manager_approve_leave")
            .first()
        )
        assert audit_row is not None
        assert "Approved with coverage" not in audit_row.detail


def test_reject_requires_remark_and_employee_sees_remark(env):
    client = env["client"]
    emp_h = env["emp_headers"]
    mgr_h = env["mgr_headers"]
    Session = env["Session"]

    client.post(
        "/api/chat",
        headers=emp_h,
        json={
            "message": f"Casual leave from {RANGE_1} for attending a family event out of town",
            "thread_id": "t-rej",
        },
    )
    client.post(
        "/api/chat/confirm",
        headers=emp_h,
        json={"thread_id": "t-rej", "approved": True},
    )
    req_id = client.get("/api/manager/requests", headers=mgr_h).json()[0]["id"]

    no_remark = client.post(
        f"/api/manager/requests/{req_id}/decision",
        headers=mgr_h,
        json={"decision": "reject", "remark": "   "},
    )
    assert no_remark.status_code == 422

    with_remark = client.post(
        f"/api/manager/requests/{req_id}/decision",
        headers=mgr_h,
        json={"decision": "reject", "remark": "Sprint release overlap"},
    )
    assert with_remark.status_code == 200
    assert with_remark.json()["manager_remark"] == "Sprint release overlap"

    bal_resp = client.post(
        "/api/chat",
        headers=emp_h,
        json={"message": "what's my balance", "thread_id": "t-bal"},
    )
    assert "Sprint release overlap" in bal_resp.json()["answer"]

    with Session() as db:
        logs = db.query(AuditLog).all()
        assert all("Sprint release overlap" not in row.detail for row in logs)
        assert all("family event" not in row.detail for row in logs)


def test_manager_approve_prompt_does_not_ask_for_leave_dates(env):
    res = env["client"].post(
        "/api/chat",
        headers=env["mgr_headers"],
        json={"message": "approve pending leaves", "thread_id": "t-mgr-chat"},
    )
    assert res.status_code == 200
    assert "manager dashboard" in res.json()["answer"].lower()


def test_calendar_reference_includes_weekday_and_next_monday():
    cal = _calendar_reference(date(2026, 12, 12))
    assert "2026-12-12 (Saturday)" in cal
    assert "2026-12-14 (Monday)" in cal


def test_date_rules_and_reason_validation():
    # Weekends and Christmas (2026-12-25) excluded: Mon Dec 21 - Fri Dec 25 = 4 working days
    assert calculate_leave_days("2026-12-21", "2026-12-25") == 4
    # Mon Dec 21 - Sun Dec 27 (excludes Dec 25 holiday + Dec 26/27 weekend) = 4 working days
    assert calculate_leave_days("2026-12-21", "2026-12-27") == 4

    # Weekend-only or holiday-only range rejected
    with pytest.raises(ValueError, match="no working days"):
        calculate_leave_days("2026-12-19", "2026-12-20")
    with pytest.raises(ValueError, match="no working days"):
        calculate_leave_days("2026-12-25", "2026-12-25")

    # Notice period rules
    with pytest.raises(ValueError, match="2 day"):
        validate_leave_dates(
            "casual", "2026-12-14", "2026-12-14", today=date(2026, 12, 13)
        )
    assert (
        validate_leave_dates(
            "casual", "2026-12-15", "2026-12-15", today=date(2026, 12, 13)
        )
        == 1
    )
    with pytest.raises(ValueError, match="14 day"):
        validate_leave_dates(
            "annual", "2026-12-14", "2026-12-18", today=date(2026, 12, 12)
        )

    # Reason length validation (10-300 chars)
    with pytest.raises(ValueError, match="10 and 300"):
        validate_reason("short")
    with pytest.raises(ValueError, match="10 and 300"):
        validate_reason("x" * 301)
    assert validate_reason("  Family function out of city  ") == "Family function out of city"
