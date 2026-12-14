from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class SourceItem(BaseModel):
    source: str
    section: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    thread_id: str | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceItem] = Field(default_factory=list)
    pending_action: dict[str, Any] | None = None
    ui: dict[str, Any] | None = None
    trace: list[str] = Field(default_factory=list)
    verification_status: str | None = None
    answer_source: str | None = None


class ConfirmRequest(BaseModel):
    thread_id: str = Field(..., min_length=1)
    approved: bool


class FormSubmitRequest(BaseModel):
    thread_id: str = Field(..., min_length=1)
    action: str = "apply_leave"
    values: dict[str, Any] = Field(default_factory=dict)
    cancelled: bool = False


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class LeaveNotification(BaseModel):
    id: int
    leave_type: str
    start_date: str
    end_date: str
    days: int
    status: str
    manager_remark: str = ""


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    full_name: str = ""
    notifications: list[LeaveNotification] = Field(default_factory=list)


class DecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    remark: str = ""


class ManagerLeaveRequestItem(BaseModel):
    id: int
    employee_username: str
    employee_name: str
    leave_type: str
    start_date: str
    end_date: str
    days: int
    status: str
    reason: str = ""
    manager_remark: str = ""
    employee_balance: int | None = None
    team_overlap: list[str] = Field(default_factory=list)
    suggestion: str = ""
    created_at: datetime | None = None


class EmployeeCreateRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    full_name: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=6, max_length=128)
    role: Literal["employee", "manager"] = "employee"
    casual: int = Field(default=12, ge=0, le=365)
    sick: int = Field(default=10, ge=0, le=365)
    annual: int = Field(default=15, ge=0, le=365)


class ResetPasswordRequest(BaseModel):
    password: str = Field(..., min_length=6, max_length=128)


class SetBalancesRequest(BaseModel):
    casual: int = Field(..., ge=0, le=365)
    sick: int = Field(..., ge=0, le=365)
    annual: int = Field(..., ge=0, le=365)


class EmployeeSummary(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    is_active: bool
    balances: dict[str, int] = Field(default_factory=dict)
