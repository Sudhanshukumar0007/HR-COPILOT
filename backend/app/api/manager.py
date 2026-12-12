from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import User, get_db
from app.schemas import (
    DecisionRequest,
    EmployeeCreateRequest,
    EmployeeSummary,
    ManagerLeaveRequestItem,
    ResetPasswordRequest,
    SetBalancesRequest,
)
from app.security import get_current_user
from app.tools import hr_api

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
    manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> list[ManagerLeaveRequestItem]:
    """List all pending leave requests for manager review."""
    rows = hr_api.list_pending_requests(actor_role=manager.role, db=db)
    return [ManagerLeaveRequestItem(**row) for row in rows]


@router.post("/requests/{request_id}/decision", response_model=ManagerLeaveRequestItem)
def decide_request(
    request_id: int,
    payload: DecisionRequest,
    manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> ManagerLeaveRequestItem:
    """Approve or reject a pending leave request inside a single DB transaction."""
    try:
        res = hr_api.decide_leave_request(
            actor_id=manager.id,
            actor_role=manager.role,
            request_id=request_id,
            decision=payload.decision,
            remark=payload.remark,
            db=db,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return ManagerLeaveRequestItem(**res)


@router.get("/employees", response_model=list[EmployeeSummary])
def list_employees(
    manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> list[EmployeeSummary]:
    """List all employees, active status, and leave balances."""
    rows = hr_api.list_employees(actor_role=manager.role, db=db)
    return [EmployeeSummary(**row) for row in rows]


@router.post("/employees", response_model=EmployeeSummary, status_code=status.HTTP_201_CREATED)
def add_employee(
    payload: EmployeeCreateRequest,
    manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> EmployeeSummary:
    """Create a new employee or manager account with initial leave balances."""
    try:
        res = hr_api.add_employee(
            actor_id=manager.id,
            actor_role=manager.role,
            username=payload.username,
            full_name=payload.full_name,
            password=payload.password,
            role=payload.role,
            balances={"casual": payload.casual, "sick": payload.sick, "annual": payload.annual},
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return EmployeeSummary(**res)


@router.post("/employees/{user_id}/deactivate", response_model=EmployeeSummary)
def deactivate_employee(
    user_id: int,
    manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> EmployeeSummary:
    """Deactivate an employee account and cancel their pending leave requests."""
    try:
        res = hr_api.deactivate_employee(
            actor_id=manager.id,
            actor_role=manager.role,
            target_user_id=user_id,
            db=db,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return EmployeeSummary(**res)


@router.post("/employees/{user_id}/reset-password", response_model=EmployeeSummary)
def reset_password(
    user_id: int,
    payload: ResetPasswordRequest,
    manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> EmployeeSummary:
    """Reset an employee's password."""
    try:
        res = hr_api.reset_employee_password(
            actor_id=manager.id,
            actor_role=manager.role,
            target_user_id=user_id,
            new_password=payload.password,
            db=db,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    return EmployeeSummary(**res)


@router.put("/employees/{user_id}/balances", response_model=EmployeeSummary)
def set_balances(
    user_id: int,
    payload: SetBalancesRequest,
    manager: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> EmployeeSummary:
    """Update an employee's leave balances."""
    try:
        res = hr_api.set_employee_balances(
            actor_id=manager.id,
            actor_role=manager.role,
            target_user_id=user_id,
            balances={"casual": payload.casual, "sick": payload.sick, "annual": payload.annual},
            db=db,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    return EmployeeSummary(**res)
