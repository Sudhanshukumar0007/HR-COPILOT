from contextlib import contextmanager
from datetime import date, timedelta
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import log_event
from app.db import LeaveBalance, LeaveRequest, SessionLocal

VALID_LEAVE_TYPES = {"casual", "sick", "annual"}

# Made-up prototype company holiday calendar (ISO YYYY-MM-DD -> Holiday Name)
HOLIDAYS: dict[str, str] = {
    "2026-01-01": "New Year's Day",
    "2026-01-26": "Republic Day",
    "2026-03-20": "Spring Holiday",
    "2026-05-01": "Labor Day",
    "2026-08-15": "Independence Day",
    "2026-10-02": "Founder's Day",
    "2026-11-09": "Autumn Holiday",
    "2026-12-25": "Christmas Day",
    "2026-12-26": "Boxing Day",
    "2027-01-01": "New Year's Day",
}

NOTICE_PERIOD_DAYS: dict[str, int] = {
    "casual": 2,
    "sick": 0,
    "annual": 0,
}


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


def validate_reason(reason: str | None) -> str:
    """Validate that leave reason is 10-300 characters after stripping whitespace."""
    cleaned = " ".join((reason or "").split())
    if len(cleaned) < 10 or len(cleaned) > 300:
        raise ValueError("Leave reason must be between 10 and 300 characters.")
    return cleaned


def calculate_leave_days(start_date: str, end_date: str) -> int:
    """Validate YYYY-MM-DD dates and return working leave days excluding weekends and holidays."""
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if end < start:
        raise ValueError("end_date cannot be before start_date")

    working_days = 0
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5 and cursor.isoformat() not in HOLIDAYS:
            working_days += 1
        cursor += timedelta(days=1)

    if working_days == 0:
        raise ValueError(
            "Selected date range has no working days (only weekends or company holidays)."
        )
    return working_days


def validate_leave_dates(
    leave_type: str,
    start_date: str,
    end_date: str,
    today: date | None = None,
) -> int:
    """Enforce working-day count and policy notice period on the server."""
    normalized_type = leave_type.strip().lower()
    if normalized_type not in VALID_LEAVE_TYPES:
        raise ValueError(f"Unsupported leave type: {leave_type}")

    ref_today = today or date.today()
    start = date.fromisoformat(start_date)
    if start < ref_today:
        raise ValueError("Leave start date cannot be in the past.")

    working_days = calculate_leave_days(start_date, end_date)
    advance_days = (start - ref_today).days

    min_notice = NOTICE_PERIOD_DAYS.get(normalized_type, 0)
    if normalized_type == "annual" and working_days >= 5:
        min_notice = 14

    if advance_days < min_notice:
        raise ValueError(
            f"{normalized_type.capitalize()} leave requires at least {min_notice} day(s) advance notice."
        )

    return working_days


def _serialize_request(req: LeaveRequest) -> dict:
    return {
        "id": req.id,
        "leave_type": req.leave_type,
        "start_date": req.start_date,
        "end_date": req.end_date,
        "days": req.days,
        "status": req.status,
        "reason": req.reason,
        "manager_remark": req.manager_remark,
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
    today: date | None = None,
    db: Session | None = None,
) -> dict:
    """Create a pending leave request idempotently for the authenticated user."""
    normalized_type = leave_type.strip().lower()
    if normalized_type not in VALID_LEAVE_TYPES:
        raise ValueError(f"Unsupported leave type: {leave_type}")
    if not idempotency_key:
        raise ValueError("idempotency_key is required")

    cleaned_reason = validate_reason(reason)
    days = validate_leave_dates(normalized_type, start_date, end_date, today=today)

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
            reason=cleaned_reason,
            manager_remark="",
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
            detail=f"request_id={req.id} type={normalized_type} days={days} reason_len={len(cleaned_reason)}",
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
            manager_remark="",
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


def list_my_requests(user_id: int, db: Session | None = None) -> list[dict]:
    """Return all leave/ticket requests belonging to the authenticated user."""
    return get_leave_balance(user_id=user_id, db=db)["requests"]


def cancel_leave(
    user_id: int,
    request_id: int,
    db: Session | None = None,
) -> dict:
    """Cancel a pending leave request owned by the authenticated user."""
    with _session_scope(db) as session:
        req = session.get(LeaveRequest, request_id)
        if req is None or req.user_id != user_id:
            raise ValueError(f"Leave request #{request_id} not found for your account.")
        if req.status != "pending":
            raise ValueError(
                f"Only pending leave requests can be cancelled (request #{request_id} is {req.status})."
            )
        req.status = "cancelled"
        session.commit()
        session.refresh(req)
        log_event(
            user_id=user_id,
            action="leave_cancelled",
            detail=f"request_id={req.id} type={req.leave_type}",
            db=session,
        )
        return _serialize_request(req)


def create_hr_ticket(
    user_id: int,
    subject: str,
    description: str,
    idempotency_key: str | None = None,
    db: Session | None = None,
) -> dict:
    """Create an HR Operations support ticket / escalation for the authenticated user."""
    clean_subject = " ".join((subject or "").split())[:80]
    clean_desc = " ".join((description or "").split())[:150]
    if len(clean_subject) < 3 or len(clean_desc) < 10:
        raise ValueError(
            "Ticket subject (>=3 chars) and description (>=10 chars) are required."
        )
    reason = f"[{clean_subject}] {clean_desc}"
    return create_escalation(
        user_id=user_id,
        reason=reason,
        leave_type="ticket",
        idempotency_key=idempotency_key,
        db=db,
    )
