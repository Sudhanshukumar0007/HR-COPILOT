from contextlib import contextmanager
from datetime import date
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import log_event
from app.db import LeaveBalance, LeaveRequest, SessionLocal

VALID_LEAVE_TYPES = {"casual", "sick", "annual"}


@contextmanager
def _session_scope(db: Session | None = None):
    if db is not None:
        yield db
        return
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def calculate_leave_days(start_date: str, end_date: str) -> int:
    """Validate YYYY-MM-DD dates and return inclusive leave days."""
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if end < start:
        raise ValueError("end_date cannot be before start_date")
    return (end - start).days + 1


def _serialize_request(req: LeaveRequest) -> dict:
    return {
        "id": req.id,
        "leave_type": req.leave_type,
        "start_date": req.start_date,
        "end_date": req.end_date,
        "days": req.days,
        "status": req.status,
        "reason": req.reason,
        "created_at": req.created_at.isoformat() if req.created_at else None,
    }


def get_leave_balance(user_id: int, db: Session | None = None) -> dict:
    """Return leave balances and existing leave requests for the authenticated user."""
    with _session_scope(db) as session:
        balances_rows = (
            session.query(LeaveBalance)
            .filter(LeaveBalance.user_id == user_id)
            .all()
        )
        balances = {row.leave_type: row.balance_days for row in balances_rows}

        request_rows = (
            session.query(LeaveRequest)
            .filter(LeaveRequest.user_id == user_id)
            .order_by(LeaveRequest.id.desc())
            .all()
        )
        requests = [_serialize_request(row) for row in request_rows]
        return {"balances": balances, "requests": requests}


def submit_leave(
    user_id: int,
    leave_type: str,
    start_date: str,
    end_date: str,
    idempotency_key: str,
    reason: str = "",
    db: Session | None = None,
) -> dict:
    """Create a pending leave request idempotently for the authenticated user."""
    normalized_type = leave_type.strip().lower()
    if normalized_type not in VALID_LEAVE_TYPES:
        raise ValueError(f"Unsupported leave type: {leave_type}")
    if not idempotency_key:
        raise ValueError("idempotency_key is required")

    days = calculate_leave_days(start_date, end_date)

    with _session_scope(db) as session:
        existing = (
            session.query(LeaveRequest)
            .filter(LeaveRequest.idempotency_key == idempotency_key)
            .first()
        )
        if existing is not None:
            return {**_serialize_request(existing), "duplicate": True}

        bal = (
            session.query(LeaveBalance)
            .filter(
                LeaveBalance.user_id == user_id,
                LeaveBalance.leave_type == normalized_type,
            )
            .first()
        )
        available = bal.balance_days if bal is not None else 0
        if days > available:
            raise ValueError(
                f"Insufficient {normalized_type} leave balance: requested {days}, available {available}"
            )

        req = LeaveRequest(
            user_id=user_id,
            leave_type=normalized_type,
            start_date=start_date,
            end_date=end_date,
            days=days,
            status="pending",
            reason=reason,
            idempotency_key=idempotency_key,
        )
        session.add(req)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            existing = (
                session.query(LeaveRequest)
                .filter(LeaveRequest.idempotency_key == idempotency_key)
                .first()
            )
            if existing is not None:
                return {**_serialize_request(existing), "duplicate": True}
            raise

        session.refresh(req)
        log_event(
            user_id=user_id,
            action="leave_submitted",
            detail=f"request_id={req.id} type={normalized_type} days={days}",
            db=session,
        )
        return {**_serialize_request(req), "duplicate": False}


def create_escalation(
    user_id: int,
    reason: str,
    leave_type: str = "other",
    start_date: str | None = None,
    end_date: str | None = None,
    idempotency_key: str | None = None,
    db: Session | None = None,
) -> dict:
    """Record an HR Operations escalation request for the authenticated user."""
    today_iso = date.today().isoformat()
    eff_start = start_date or today_iso
    eff_end = end_date or eff_start
    try:
        days = calculate_leave_days(eff_start, eff_end)
    except ValueError:
        eff_start = today_iso
        eff_end = today_iso
        days = 0

    idem_key = idempotency_key or f"esc-{user_id}-{uuid.uuid4().hex[:12]}"

    with _session_scope(db) as session:
        existing = (
            session.query(LeaveRequest)
            .filter(LeaveRequest.idempotency_key == idem_key)
            .first()
        )
        if existing is not None:
            return {**_serialize_request(existing), "duplicate": True}

        req = LeaveRequest(
            user_id=user_id,
            leave_type=leave_type.strip().lower() or "other",
            start_date=eff_start,
            end_date=eff_end,
            days=days,
            status="escalated",
            reason=reason[:240],
            idempotency_key=idem_key,
        )
        session.add(req)
        session.commit()
        session.refresh(req)
        log_event(
            user_id=user_id,
            action="hr_escalation",
            detail=f"request_id={req.id} type={req.leave_type}",
            db=session,
        )
        return {**_serialize_request(req), "duplicate": False}
