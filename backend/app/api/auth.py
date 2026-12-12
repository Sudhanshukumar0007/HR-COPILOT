from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.audit import log_event
from app.db import LeaveRequest, User, get_db
from app.schemas import LeaveNotification, LoginRequest, TokenResponse
from app.security import create_access_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate user credentials, emit unseen decision notifications, and return JWT."""
    user = db.query(User).filter(User.username == payload.username).first()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        log_event(
            user_id=user.id if user else None,
            action="login_failed",
            detail=f"username={payload.username} active={user.is_active if user else False}",
            db=db,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username, password, or deactivated account",
        )

    unseen = (
        db.query(LeaveRequest)
        .filter(
            LeaveRequest.user_id == user.id,
            LeaveRequest.status.in_(["approved", "rejected"]),
            LeaveRequest.notified.is_(False),
        )
        .order_by(LeaveRequest.id.asc())
        .all()
    )
    notifications = [
        LeaveNotification(
            id=req.id,
            leave_type=req.leave_type,
            start_date=req.start_date,
            end_date=req.end_date,
            days=req.days,
            status=req.status,
            manager_remark=req.manager_remark,
        )
        for req in unseen
    ]
    for req in unseen:
        req.notified = True

    token = create_access_token(user_id=user.id, username=user.username, role=user.role)
    log_event(
        user_id=user.id,
        action="login_success",
        detail=f"role={user.role} notifications={len(notifications)}",
        db=db,
    )
    db.commit()
    return TokenResponse(
        access_token=token,
        role=user.role,
        username=user.username,
        full_name=user.full_name,
        notifications=notifications,
    )
