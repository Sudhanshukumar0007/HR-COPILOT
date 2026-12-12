from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.audit import log_event
from app.db import LeaveBalance, LeaveRequest, User, get_db
from app.schemas import DecisionRequest, ManagerLeaveRequestItem
from app.security import get_current_user

router = APIRouter(prefix="/manager", tags=["manager"])


def require_manager(current_user: User = Depends(get_current_user)) -> User:
    """Reject non-manager users with 403 Forbidden."""
    if current_user.role != "manager":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manager role required",
        )
    return current_user


@router.get("/requests", response_model=list[ManagerLeaveRequestItem])
def list_pending_requests(
    _: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> list[ManagerLeaveRequestItem]:
    """List all pending leave requests for manager review."""
    rows = (
        db.query(LeaveRequest, User)
        .join(User, LeaveRequest.user_id == User.id)
        .filter(LeaveRequest.status == "pending")
        .order_by(LeaveRequest.id.asc())
        .all()
    )
    return [
        ManagerLeaveRequestItem(
            id=req.id,
            employee_username=user.username,
            employee_name=user.full_name or user.username,
            leave_type=req.leave_type,
            start_date=req.start_date,
            end_date=req.end_date,
            days=req.days,
            status=req.status,
            reason=req.reason,
            manager_remark=req.manager_remark,
            created_at=req.created_at,
        )
        for req, user in rows
    ]


@router.post("/requests/{request_id}/decision", response_model=ManagerLeaveRequestItem)
def decide_request(
    request_id: int,
    payload: DecisionRequest,
    manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> ManagerLeaveRequestItem:
    """Approve or reject a pending leave request inside a single DB transaction."""
    req = db.get(LeaveRequest, request_id)
    if req is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Leave request not found",
        )
    if req.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Leave request is already {req.status}",
        )

    employee = db.get(User, req.user_id)
    now = datetime.now(timezone.utc)
    remark = " ".join((payload.remark or "").split())[:300]

    if payload.decision == "reject" and not remark:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A manager remark is required when rejecting a leave request",
        )

    if payload.decision == "approve":
        bal = (
            db.query(LeaveBalance)
            .filter(
                LeaveBalance.user_id == req.user_id,
                LeaveBalance.leave_type == req.leave_type,
            )
            .first()
        )
        if bal is None or bal.balance_days < req.days:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Insufficient leave balance to approve request",
            )
        bal.balance_days -= req.days
        req.status = "approved"
    else:
        req.status = "rejected"

    req.manager_remark = remark
    req.decided_by = manager.id
    req.decided_at = now
    log_event(
        user_id=manager.id,
        action=f"manager_{payload.decision}_leave",
        detail=(
            f"request_id={req.id} employee_id={req.user_id} "
            f"days={req.days} status={req.status} has_remark={bool(remark)}"
        ),
        db=db,
    )
    db.refresh(req)

    return ManagerLeaveRequestItem(
        id=req.id,
        employee_username=employee.username if employee else "unknown",
        employee_name=(employee.full_name or employee.username) if employee else "unknown",
        leave_type=req.leave_type,
        start_date=req.start_date,
        end_date=req.end_date,
        days=req.days,
        status=req.status,
        reason=req.reason,
        manager_remark=req.manager_remark,
        created_at=req.created_at,
    )
