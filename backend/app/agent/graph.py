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
    agent_node,
    collect_form,
    confirm_write,
    execute_write,
    tools_node,
    verify_answer,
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


def _route_after_agent(state: AgentState) -> str:
    last_msg = state["messages"][-1]
    if getattr(last_msg, "tool_calls", None):
        return "tools"
    return "verify" if state.get("verification_required") else "end"


def _route_after_tools(state: AgentState) -> str:
    pw = state.get("pending_write")
    if not pw:
        return "agent"
    if pw.get("needs_form"):
        return "collect_form"
    return "confirm_write"


def _route_after_form(state: AgentState) -> str:
    pw = state.get("pending_write")
    if pw is None:
        return "end"
    if pw.get("needs_form"):
        return "collect_form"
    return "confirm_write"


def _route_after_confirm(state: AgentState) -> str:
    if state.get("confirmed"):
        return "execute_write"
    return "end"


def build_graph(
    llm: BaseChatModel | None = None,
    checkpointer: SqliteSaver | None = None,
    store: Chroma | None = None,
    db: Session | None = None,
):
    """Build and compile the HR Copilot tool-calling LangGraph with SQLite checkpointing."""
    if checkpointer is None:
        conn = sqlite3.connect(str(DEFAULT_CHECKPOINT_DB), check_same_thread=False)
        checkpointer = SqliteSaver(conn)

    graph = StateGraph(AgentState)

    graph.add_node(
        "agent",
        lambda s, config: agent_node(s, config=config, llm=llm, store=store, db=db),
    )
    graph.add_node(
        "tools",
        lambda s, config: tools_node(s, config=config, store=store, db=db),
    )
    graph.add_node(
        "collect_form",
        lambda s, config: collect_form(s, config=config, db=db),
    )
    graph.add_node("confirm_write", confirm_write)
    graph.add_node(
        "execute_write",
        lambda s, config: execute_write(s, config=config, db=db),
    )
    graph.add_node("verify", lambda s: verify_answer(s, llm=llm))

    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        _route_after_agent,
        {"tools": "tools", "verify": "verify", "end": END},
    )
    graph.add_edge("verify", END)
    graph.add_conditional_edges(
        "tools",
        _route_after_tools,
        {
            "agent": "agent",
            "collect_form": "collect_form",
            "confirm_write": "confirm_write",
        },
    )
    graph.add_conditional_edges(
        "collect_form",
        _route_after_form,
        {
            "collect_form": "collect_form",
            "confirm_write": "confirm_write",
            "end": END,
        },
    )
    graph.add_conditional_edges(
        "confirm_write",
        _route_after_confirm,
        {"execute_write": "execute_write", "end": END},
    )
    graph.add_edge("execute_write", END)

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


def _active_interrupt_value(snapshot: Any) -> dict[str, Any] | None:
    if not snapshot or not getattr(snapshot, "tasks", None):
        return None
    for task in snapshot.tasks:
        interrupts = getattr(task, "interrupts", None) or ()
        if interrupts:
            val = getattr(interrupts[0], "value", interrupts[0])
            if isinstance(val, dict):
                return val
    return None


def _format_confirm_prompt(pending: dict[str, Any]) -> str:
    action_type = pending.get("type")
    if action_type == "apply_leave":
        start_day = date.fromisoformat(pending["start_date"]).strftime("%a")
        end_day = date.fromisoformat(pending["end_date"]).strftime("%a")
        return (
            f"Please confirm your {pending['leave_type']} leave request for "
            f"{pending['start_date']} ({start_day}) to {pending['end_date']} ({end_day}) "
            f"({pending['days']} working day(s))."
        )
    if action_type == "cancel_leave":
        return (
            f"Please confirm cancelling leave request #{pending['request_id']} "
            f"({pending['leave_type']} {pending['start_date']} to {pending['end_date']})."
        )
    if action_type == "create_hr_ticket":
        return f"Please confirm creating HR ticket: {pending.get('subject', '')}."
    if action_type == "decide_leave":
        return (
            f"Please confirm {pending['decision']} for request #{pending['request_id']} "
            f"({pending['employee_username']}: {pending['leave_type']} {pending['start_date']} to {pending['end_date']})."
        )
    if action_type == "deactivate_employee":
        return (
            f"Please confirm deactivating employee '{pending['username']}' ({pending['full_name']})."
        )
    return "Please confirm the pending action."


def _format_graph_output(result: dict[str, Any]) -> dict[str, Any]:
    intr = _extract_interrupt_payload(result)
    if intr is not None:
        if intr.get("type") == "form":
            msg = intr.get("error") or f"Please complete the {intr.get('title', 'request')} form below."
            return {
                "answer": msg,
                "sources": [],
                "pending_action": None,
                "ui": intr,
                "trace": result.get("trace", []),
                "verification_status": result.get("verification_status"),
                "answer_source": result.get("answer_source"),
            }
        return {
            "answer": _format_confirm_prompt(intr),
            "sources": [],
            "pending_action": intr,
            "ui": None,
            "trace": result.get("trace", []),
            "verification_status": result.get("verification_status"),
            "answer_source": result.get("answer_source"),
        }

    return {
        "answer": result.get("answer", ""),
        "sources": result.get("sources", []),
        "pending_action": None,
        "ui": None,
        "trace": result.get("trace", []),
        "verification_status": result.get("verification_status"),
        "answer_source": result.get("answer_source"),
    }


def run_chat_turn(
    user_id: int,
    role: str,
    message: str,
    thread_id: str,
    graph: Any | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    """Run one user turn through the tool-calling graph after verifying thread ownership."""
    ensure_thread_owner(thread_id=thread_id, user_id=user_id, db=db)
    target_graph = graph or get_graph()
    config = {"configurable": {"thread_id": thread_id, "db": db}}

    snapshot = target_graph.get_state(config)
    active_intr = _active_interrupt_value(snapshot)
    if active_intr is not None:
        if active_intr.get("type") == "form":
            # Step 7.7: A new chat message while a form is open cancels that form.
            target_graph.invoke(Command(resume={"cancelled": True}), config=config)
        else:
            return {
                "answer": "You have a pending action awaiting confirmation. Please Confirm or Cancel it first.",
                "sources": [],
                "pending_action": active_intr,
                "ui": None,
                "trace": [],
            }

    result = target_graph.invoke(
        {
            "messages": [HumanMessage(content=message)],
            "user_id": user_id,
            "role": role,
            "tool_calls_count": 0,
            "sources": [],
            "evidence": [],
            "verification_required": False,
            "verification_status": None,
            "answer_source": None,
            "query": message,
            "pending_action": None,
            "pending_write": None,
            "ui": None,
            "confirmed": None,
            "trace": [],
        },
        config=config,
    )
    return _format_graph_output(result)


def submit_chat_form(
    user_id: int,
    thread_id: str,
    values: dict[str, Any],
    cancelled: bool = False,
    graph: Any | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    """Resume an open form interrupt with user-submitted form values or cancellation."""
    ensure_thread_owner(thread_id=thread_id, user_id=user_id, db=db)
    target_graph = graph or get_graph()
    config = {"configurable": {"thread_id": thread_id, "db": db}}

    snapshot = target_graph.get_state(config)
    active_intr = _active_interrupt_value(snapshot)
    if active_intr is None or active_intr.get("type") != "form":
        return {
            "answer": "No open form to submit; it may have been cancelled or already completed.",
            "sources": [],
            "pending_action": None,
            "ui": None,
            "trace": [],
        }

    result = target_graph.invoke(
        Command(resume={"cancelled": cancelled, "values": values}),
        config=config,
    )
    return _format_graph_output(result)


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
    active_intr = _active_interrupt_value(snapshot)
    if active_intr is None or active_intr.get("type") == "form":
        return {
            "answer": "No pending action to confirm; your request has already been processed or cancelled.",
            "sources": [],
            "pending_action": None,
            "ui": None,
            "trace": [],
        }

    result = target_graph.invoke(
        Command(resume={"approved": approved}),
        config=config,
    )
    return _format_graph_output(result)
