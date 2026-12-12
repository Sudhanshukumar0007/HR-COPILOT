from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.db import Base, User, get_db
from app.main import app
from app.security import create_access_token, hash_password


@pytest.fixture()
def auth_client(monkeypatch):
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
        db.add(
            User(
                username="alice",
                password_hash=hash_password("correct-pass"),
                role="employee",
                full_name="Alice Patel",
            )
        )
        db.commit()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


def test_chat_requires_token(auth_client):
    res = auth_client.post("/api/chat", json={"message": "hello", "thread_id": "t1"})
    assert res.status_code == 401


def test_wrong_password_rejected(auth_client):
    res = auth_client.post(
        "/api/auth/login",
        json={"username": "alice", "password": "wrong-password"},
    )
    assert res.status_code == 401


def test_expired_token_rejected(auth_client):
    expired = create_access_token(
        user_id=1,
        username="alice",
        role="employee",
        expires_delta=timedelta(seconds=-5),
    )
    res = auth_client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {expired}"},
        json={"message": "hello", "thread_id": "t1"},
    )
    assert res.status_code == 401


def test_valid_login_returns_token_and_role(auth_client):
    res = auth_client.post(
        "/api/auth/login",
        json={"username": "alice", "password": "correct-pass"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["role"] == "employee"
    assert body["username"] == "alice"
    assert body["access_token"]
