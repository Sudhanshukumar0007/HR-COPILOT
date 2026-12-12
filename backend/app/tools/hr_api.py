from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.audit import log_event
from app.db import LeaveBalance, LeaveRequest, SessionLocal, User
from app.security import hash_password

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


def list_holidays_in_range(start_date: str, end_date: str) -> list[dict[str, str]]:
    """Return company holidays falling within [start_date, end_date]."""
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    found: list[dict[str, str]] = []
    cursor = start
    while cursor <= end:
        iso = cursor.isoformat()
        if iso in HOLIDAYS:
            found.append({"date": iso, "name": HOLIDAYS[iso]})
        cursor += timedelta(days=1)
    return found


def find_overlapping_requests(
    user_id: int,
    start_date: str,
    end_date: str,
    db: Session | None = None,
) -> list[dict]:
    """Return active (pending/approved) leave requests for user_id overlapping [start_date, end_date]."""
    with _session_scope(db) as session:
        rows = (
            session.query(LeaveRequest)
            .filter(
                LeaveRequest.user_id == user_id,
                LeaveRequest.status.in_(["pending", "approved"]),
                LeaveRequest.start_date <= end_date,
                LeaveRequest.end_date >= start_date,
            )
            .order_by(LeaveRequest.id.asc())
            .all()
        )
        return [_serialize_request(r) for r in rows]


def plan_leave_request(
    user_id: int,
    leave_type: str,
    start_date: str,
    end_date: str,
    days: int,
    balance: int,
    db: Session | None = None,
) -> dict:
    """Return non-binding planning warnings before a leave request is confirmed."""
    holidays = list_holidays_in_range(start_date, end_date)
    overlaps = find_overlapping_requests(user_id, start_date, end_date, db=db)
    suggestions: list[str] = []
    if days > balance:
        suggestions.append(f"Choose at most {balance} working day(s), or ask HR Operations about an exception.")
    if overlaps:
        suggestions.append("Choose dates that do not overlap your pending or approved leave requests.")
    if holidays:
        names = ", ".join(f"{item['date']} ({item['name']})" for item in holidays)
        suggestions.append(f"Company holidays in this range are excluded from the day count: {names}.")
    return {
        "balance": balance,
        "holidays": holidays,
        "overlapping_requests": overlaps,
        "suggestions": suggestions,
    }


def next_valid_start_date(
    leave_type: str,
    min_after: date,
) -> date:
    """Find the next working date at or after min_after satisfying notice and calendar rules."""
    cursor = min_after
    for _ in range(60):
        if cursor.weekday() < 5 and cursor.isoformat() not in HOLIDAYS:
            return cursor
        cursor += timedelta(days=1)
    return min_after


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
            session.flush()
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
        session.commit()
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
        session.flush()
        session.refresh(req)
        log_event(
            user_id=user_id,
            action="hr_escalation",
            detail=f"request_id={req.id} type={req.leave_type}",
            db=session,
        )
        session.commit()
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
        log_event(
            user_id=user_id,
            action="leave_cancelled",
            detail=f"request_id={req.id} type={req.leave_type}",
            db=session,
        )
        session.commit()
        session.refresh(req)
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


def _require_manager_role(actor_role: str) -> None:
    if actor_role != "manager":
        raise PermissionError("Manager role required")


def list_pending_requests(actor_role: str, db: Session | None = None) -> list[dict]:
    """List all pending leave requests with non-binding balance, overlap, and review suggestions (manager only)."""
    _require_manager_role(actor_role)
    with _session_scope(db) as session:
        rows = (
            session.query(LeaveRequest, User)
            .join(User, LeaveRequest.user_id == User.id)
            .filter(LeaveRequest.status == "pending")
            .order_by(LeaveRequest.id.asc())
            .all()
        )
        results: list[dict] = []
        for req, user in rows:
            bal_row = (
                session.query(LeaveBalance)
                .filter(
                    LeaveBalance.user_id == req.user_id,
                    LeaveBalance.leave_type == req.leave_type,
                )
                .first()
            )
            emp_balance = bal_row.balance_days if bal_row is not None else 0

            overlap_rows = (
                session.query(LeaveRequest, User)
                .join(User, LeaveRequest.user_id == User.id)
                .filter(
                    LeaveRequest.id != req.id,
                    LeaveRequest.user_id != req.user_id,
                    LeaveRequest.status.in_(["approved", "pending"]),
                    LeaveRequest.start_date <= req.end_date,
                    LeaveRequest.end_date >= req.start_date,
                )
                .all()
            )
            overlaps = sorted({u.username for _, u in overlap_rows})

            if req.days > emp_balance:
                suggestion = (
                    f"Caution: requested {req.days}d exceeds {user.username}'s "
                    f"{req.leave_type} balance ({emp_balance}d)."
                )
            elif overlaps:
                suggestion = (
                    f"Check coverage: overlaps with {', '.join(overlaps)} "
                    f"(verify 60% team coverage guideline)."
                )
            else:
                suggestion = (
                    f"Looks good: sufficient balance ({emp_balance}d) and no team leave overlap."
                )

            results.append(
                {
                    "id": req.id,
                    "employee_username": user.username,
                    "employee_name": user.full_name or user.username,
                    "leave_type": req.leave_type,
                    "start_date": req.start_date,
                    "end_date": req.end_date,
                    "days": req.days,
                    "status": req.status,
                    "reason": req.reason,
                    "manager_remark": req.manager_remark,
                    "employee_balance": emp_balance,
                    "team_overlap": overlaps,
                    "suggestion": suggestion,
                    "created_at": req.created_at,
                }
            )
        return results


def decide_leave_request(
    actor_id: int,
    actor_role: str,
    request_id: int,
    decision: str,
    remark: str = "",
    db: Session | None = None,
) -> dict:
    """Approve or reject a pending leave request inside one transaction (manager only)."""
    _require_manager_role(actor_role)
    norm_decision = (decision or "").strip().lower()
    if norm_decision not in {"approve", "reject"}:
        raise ValueError("Decision must be 'approve' or 'reject'.")

    clean_remark = " ".join((remark or "").split())[:300]
    if norm_decision == "reject" and not clean_remark:
        raise ValueError("A manager remark is required when rejecting a leave request")

    with _session_scope(db) as session:
        req = session.get(LeaveRequest, request_id)
        if req is None:
            raise LookupError("Leave request not found")
        if req.status != "pending":
            raise RuntimeError(f"Leave request is already {req.status}")

        employee = session.get(User, req.user_id)
        next_status = "approved" if norm_decision == "approve" else "rejected"
        claimed = session.execute(
            update(LeaveRequest)
            .where(LeaveRequest.id == request_id, LeaveRequest.status == "pending")
            .values(
                status=next_status,
                manager_remark=clean_remark,
                decided_by=actor_id,
                decided_at=datetime.now(timezone.utc),
            )
        )
        if claimed.rowcount != 1:
            raise RuntimeError("Leave request was already decided")

        if norm_decision == "approve":
            deducted = session.execute(
                update(LeaveBalance)
                .where(
                    LeaveBalance.user_id == req.user_id,
                    LeaveBalance.leave_type == req.leave_type,
                    LeaveBalance.balance_days >= req.days,
                )
                .values(balance_days=LeaveBalance.balance_days - req.days)
            )
            if deducted.rowcount != 1:
                session.rollback()
                raise RuntimeError("Insufficient leave balance to approve request")

        session.refresh(req)
        log_event(
            user_id=actor_id,
            action=f"manager_{norm_decision}_leave",
            detail=(
                f"request_id={req.id} employee_id={req.user_id} "
                f"days={req.days} status={req.status} has_remark={bool(clean_remark)}"
            ),
            db=session,
        )
        session.commit()
        return {
            "id": req.id,
            "employee_username": employee.username if employee else "unknown",
            "employee_name": (employee.full_name or employee.username) if employee else "unknown",
            "leave_type": req.leave_type,
            "start_date": req.start_date,
            "end_date": req.end_date,
            "days": req.days,
            "status": req.status,
            "reason": req.reason,
            "manager_remark": req.manager_remark,
            "created_at": req.created_at,
        }


def _serialize_employee(user: User, session: Session) -> dict:
    bal_rows = (
        session.query(LeaveBalance)
        .filter(LeaveBalance.user_id == user.id)
        .all()
    )
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "balances": {b.leave_type: b.balance_days for b in bal_rows},
    }


def list_employees(actor_role: str, db: Session | None = None) -> list[dict]:
    """List all employees and their balances (manager only)."""
    _require_manager_role(actor_role)
    with _session_scope(db) as session:
        users = session.query(User).order_by(User.id.asc()).all()
        return [_serialize_employee(u, session) for u in users]


def add_employee(
    actor_id: int,
    actor_role: str,
    username: str,
    full_name: str,
    password: str,
    role: str = "employee",
    balances: dict[str, int] | None = None,
    db: Session | None = None,
) -> dict:
    """Create a new active user with initial leave balances (manager only)."""
    _require_manager_role(actor_role)
    clean_username = " ".join((username or "").split()).lower()
    clean_name = " ".join((full_name or "").split())
    clean_role = (role or "employee").strip().lower()
    if len(clean_username) < 2 or not clean_name:
        raise ValueError("Username (>=2 chars) and full name are required.")
    if len(password or "") < 6:
        raise ValueError("Password must be at least 6 characters.")
    if clean_role not in {"employee", "manager"}:
        raise ValueError("Role must be 'employee' or 'manager'.")

    default_bal = {"casual": 12, "sick": 10, "annual": 15}
    if balances:
        for k in VALID_LEAVE_TYPES:
            if k in balances:
                val = int(balances[k])
                if val < 0:
                    raise ValueError("Leave balances cannot be negative.")
                default_bal[k] = val

    with _session_scope(db) as session:
        existing = session.query(User).filter(User.username == clean_username).first()
        if existing is not None:
            raise RuntimeError(f"Username '{clean_username}' already exists")

        user = User(
            username=clean_username,
            password_hash=hash_password(password),
            role=clean_role,
            full_name=clean_name,
            is_active=True,
        )
        session.add(user)
        session.flush()
        for lt, days in default_bal.items():
            session.add(LeaveBalance(user_id=user.id, leave_type=lt, balance_days=days))
        log_event(
            user_id=actor_id,
            action="manager_add_employee",
            detail=f"target_id={user.id} username={clean_username} role={clean_role}",
            db=session,
        )
        session.commit()
        session.refresh(user)
        return _serialize_employee(user, session)


def deactivate_employee(
    actor_id: int,
    actor_role: str,
    target_user_id: int,
    db: Session | None = None,
) -> dict:
    """Deactivate a user and cancel their pending leave requests (manager only)."""
    _require_manager_role(actor_role)
    if target_user_id == actor_id:
        raise ValueError("Managers cannot deactivate themselves")

    with _session_scope(db) as session:
        user = session.get(User, target_user_id)
        if user is None:
            raise LookupError("Employee not found")

        user.is_active = False
        pending_reqs = (
            session.query(LeaveRequest)
            .filter(
                LeaveRequest.user_id == target_user_id,
                LeaveRequest.status == "pending",
            )
            .all()
        )
        for req in pending_reqs:
            req.status = "cancelled"
            req.manager_remark = "Auto-cancelled on account deactivation"

        log_event(
            user_id=actor_id,
            action="manager_deactivate_employee",
            detail=f"target_id={user.id} cancelled_pending={len(pending_reqs)}",
            db=session,
        )
        session.commit()
        session.refresh(user)
        return _serialize_employee(user, session)


def reset_employee_password(
    actor_id: int,
    actor_role: str,
    target_user_id: int,
    new_password: str,
    db: Session | None = None,
) -> dict:
    """Reset a user's password (manager only; password is never logged)."""
    _require_manager_role(actor_role)
    if len(new_password or "") < 6:
        raise ValueError("Password must be at least 6 characters.")

    with _session_scope(db) as session:
        user = session.get(User, target_user_id)
        if user is None:
            raise LookupError("Employee not found")
        user.password_hash = hash_password(new_password)
        log_event(
            user_id=actor_id,
            action="manager_reset_password",
            detail=f"target_id={user.id}",
            db=session,
        )
        session.commit()
        session.refresh(user)
        return _serialize_employee(user, session)


def set_employee_balances(
    actor_id: int,
    actor_role: str,
    target_user_id: int,
    balances: dict[str, int],
    db: Session | None = None,
) -> dict:
    """Update a user's leave balances (manager only)."""
    _require_manager_role(actor_role)
    with _session_scope(db) as session:
        user = session.get(User, target_user_id)
        if user is None:
            raise LookupError("Employee not found")
        for lt in VALID_LEAVE_TYPES:
            if lt not in balances:
                continue
            days = int(balances[lt])
            if days < 0:
                raise ValueError("Leave balances cannot be negative.")
            bal = (
                session.query(LeaveBalance)
                .filter(
                    LeaveBalance.user_id == target_user_id,
                    LeaveBalance.leave_type == lt,
                )
                .first()
            )
            if bal is None:
                session.add(LeaveBalance(user_id=target_user_id, leave_type=lt, balance_days=days))
            else:
                bal.balance_days = days

        log_event(
            user_id=actor_id,
            action="manager_set_balances",
            detail=f"target_id={user.id}",
            db=session,
        )
        session.commit()
        session.refresh(user)
        return _serialize_employee(user, session)
