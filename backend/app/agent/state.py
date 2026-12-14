from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    """LangGraph tool-calling agent and form/confirmation state."""

    messages: Annotated[list[AnyMessage], add_messages]
    user_id: int
    role: str
    tool_calls_count: int
    sources: list[dict[str, str]]
    evidence: list[dict[str, str]]
    verification_required: bool
    verification_status: str | None
    answer_source: str | None
    query: str
    pending_action: dict[str, Any] | None
    pending_write: dict[str, Any] | None
    ui: dict[str, Any] | None
    trace: list[str]
    confirmed: bool | None
    answer: str
