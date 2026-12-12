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


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    full_name: str = ""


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
    created_at: datetime | None = None
