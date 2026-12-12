from datetime import date
from functools import lru_cache
from pathlib import Path
import sqlite3
from typing import Any

from langchain_chroma import Chroma
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from sqlalchemy.orm import Session

from app.agent.nodes import (
    balance_answer,
    check_balance,
    classify_intent,
    collect_leave_details,
    confirm,
    escalate,
    other_answer,
    policy_answer,
    submit,
)
from app.agent.state import AgentState
from app.db import ChatThread, SessionLocal

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_CHECKPOINT_DB = BACKEND_DIR / "agent_checkpoints.db"


class ThreadAccessError(PermissionError):
    """Raised when a user tries to access another user's conversation thread."""


def ensure_thread_owner(thread_id: str, user_id: int, db: Session | None = None) -> None:
    """Bind a new thread_id to user_id, or reject if owned by a different user."""
    if db is not None:
        _check_or_bind_thread(thread_id, user_id, db)
        return

    with SessionLocal() as session:
        _check_or_bind_thread(thread_id, user_id, session)


def _check_or_bind_thread(thread_id: str, user_id: int, session: Session) -> None:
    existing = session.get(ChatThread, thread_id)
    if existing is None:
        session.add(ChatThread(thread_id=thread_id, user_id=user_id))
        session.commit()
        return
    if existing.user_id != user_id:
        raise ThreadAccessError("Thread belongs to another user")


def _route_intent(state: AgentState) -> str:
    intent = state.get("intent", "other")
    if intent == "policy":
        return "policy"
    if intent == "leave":
        return "details"
    if intent == "balance":
        return "balance"
    return "other"


def _route_details(state: AgentState) -> str:
    if state.get("needs_clarification"):
        return "clarify"
    if state.get("needs_escalation"):
        return "escalate"
    return "check_balance"


def _route_balance(state: AgentState) -> str:
    if state.get("needs_escalation"):
        return "escalate"
    return "confirm"


def _route_confirm(state: AgentState) -> str:
    if state.get("confirmed"):
        return "submit"
    return "cancelled"


def build_graph(
    llm: BaseChatModel | None = None,
    checkpointer: SqliteSaver | None = None,
    store: Chroma | None = None,
    db: Session | None = None,
):
    """Build and compile the HR Copilot LangGraph workflow with SQLite checkpointing."""
    if checkpointer is None:
        conn = sqlite3.connect(str(DEFAULT_CHECKPOINT_DB), check_same_thread=False)
        checkpointer = SqliteSaver(conn)

    graph = StateGraph(AgentState)

    graph.add_node("classify_intent", lambda s: classify_intent(s, llm=llm))
    graph.add_node("policy", lambda s: policy_answer(s, llm=llm, store=store))
    graph.add_node("balance", lambda s, config: balance_answer(s, config=config, db=db))
    graph.add_node("other", other_answer)
    graph.add_node("details", lambda s: collect_leave_details(s, llm=llm))
    graph.add_node("check_balance", lambda s, config: check_balance(s, config=config, db=db))
    graph.add_node("confirm", confirm)
    graph.add_node("submit", lambda s, config: submit(s, config=config, db=db))
    graph.add_node("escalate", lambda s, config: escalate(s, config=config, db=db))

    graph.add_edge(START, "classify_intent")
    graph.add_conditional_edges(
        "classify_intent",
        _route_intent,
        {
            "policy": "policy",
            "details": "details",
            "balance": "balance",
            "other": "other",
        },
    )
    graph.add_edge("policy", END)
    graph.add_edge("balance", END)
    graph.add_edge("other", END)

    graph.add_conditional_edges(
        "details",
        _route_details,
        {
            "clarify": END,
            "escalate": "escalate",
            "check_balance": "check_balance",
        },
    )
    graph.add_conditional_edges(
        "check_balance",
        _route_balance,
        {
            "escalate": "escalate",
            "confirm": "confirm",
        },
    )
    graph.add_conditional_edges(
        "confirm",
        _route_confirm,
        {
            "submit": "submit",
            "cancelled": END,
        },
    )
    graph.add_edge("submit", END)
    graph.add_edge("escalate", END)

    return graph.compile(checkpointer=checkpointer)


@lru_cache
def get_graph():
    """Return cached production LangGraph compiled with SQLite checkpointer."""
    return build_graph()


def _extract_interrupt_payload(result: dict[str, Any]) -> dict[str, Any] | None:
    interrupts = result.get("__interrupt__")
    if not interrupts:
        return None
    first = interrupts[0]
    value = getattr(first, "value", first)
    return value if isinstance(value, dict) else {"value": value}


def run_chat_turn(
    user_id: int,
    role: str,
    message: str,
    thread_id: str,
    graph: Any | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    """Run one user turn through the graph after verifying thread ownership."""
    ensure_thread_owner(thread_id=thread_id, user_id=user_id, db=db)
    target_graph = graph or get_graph()
    config = {"configurable": {"thread_id": thread_id, "db": db}}

    snapshot = target_graph.get_state(config)
    if snapshot and snapshot.tasks:
        pending = snapshot.values.get("pending_action")
        return {
            "answer": "You have a pending leave request awaiting confirmation. Please Confirm or Cancel it first.",
            "sources": [],
            "pending_action": pending,
        }

    result = target_graph.invoke(
        {
            "messages": [HumanMessage(content=message)],
            "user_id": user_id,
            "role": role,
        },
        config=config,
    )

    pending = _extract_interrupt_payload(result)
    if pending is not None:
        start_day = date.fromisoformat(pending["start_date"]).strftime("%a")
        end_day = date.fromisoformat(pending["end_date"]).strftime("%a")
        answer = (
            f"Please confirm your {pending['leave_type']} leave request for "
            f"{pending['start_date']} ({start_day}) to {pending['end_date']} ({end_day}) "
            f"({pending['days']} working day(s))."
        )
        return {
            "answer": answer,
            "sources": [],
            "pending_action": pending,
        }

    return {
        "answer": result.get("answer", ""),
        "sources": result.get("sources", []),
        "pending_action": None,
    }


def confirm_chat_action(
    user_id: int,
    thread_id: str,
    approved: bool,
    graph: Any | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    """Resume an interrupted confirmation step for the thread owner."""
    ensure_thread_owner(thread_id=thread_id, user_id=user_id, db=db)
    target_graph = graph or get_graph()
    config = {"configurable": {"thread_id": thread_id, "db": db}}

    snapshot = target_graph.get_state(config)
    if not snapshot or not snapshot.tasks:
        return {
            "answer": "No pending action to confirm; your request has already been processed or cancelled.",
            "sources": [],
            "pending_action": None,
        }

    result = target_graph.invoke(
        Command(resume={"approved": approved}),
        config=config,
    )
    return {
        "answer": result.get("answer", ""),
        "sources": result.get("sources", []),
        "pending_action": None,
    }
