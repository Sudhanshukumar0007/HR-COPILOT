from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    """LangGraph conversation and workflow state."""

    messages: Annotated[list[AnyMessage], add_messages]
    user_id: int
    role: str
    intent: str
    leave_type: str | None
    start_date: str | None
    end_date: str | None
    reason: str | None
    days: int | None
    remaining_balance: int | None
    sources: list[dict[str, str]]
    pending_action: dict[str, Any] | None
    needs_clarification: bool
    needs_escalation: bool
    escalation_reason: str | None
    idempotency_key: str | None
    confirmed: bool | None
    answer: str
