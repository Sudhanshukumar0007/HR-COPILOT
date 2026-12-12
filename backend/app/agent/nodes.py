from datetime import date
import uuid
from typing import Any, Literal

from langchain_chroma import Chroma
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.state import AgentState
from app.llm import get_llm
from app.rag.chain import answer as rag_answer
from app.tools.hr_api import (
    VALID_LEAVE_TYPES,
    calculate_leave_days,
    create_escalation,
    get_leave_balance,
    submit_leave,
)


class IntentClassification(BaseModel):
    intent: Literal["policy", "leave", "balance", "other"]


class LeaveDetailsExtraction(BaseModel):
    leave_type: str | None = Field(
        default=None,
        description="Leave type such as casual, sick, or annual if mentioned.",
    )
    start_date: str | None = Field(
        default=None,
        description="Start date in YYYY-MM-DD format if mentioned.",
    )
    end_date: str | None = Field(
        default=None,
        description="End date in YYYY-MM-DD format if mentioned.",
    )
    needs_escalation: bool = Field(
        default=False,
        description="True only if user explicitly asks to escalate or describes an exceptional/unsupported case.",
    )
    escalation_reason: str | None = None


def _last_user_text(state: AgentState) -> str:
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage) or getattr(msg, "type", "") == "human":
            return str(msg.content).strip()
    return ""


def _recent_conversation_text(state: AgentState, limit: int = 6) -> str:
    lines = []
    for msg in state.get("messages", [])[-limit:]:
        role = "User" if getattr(msg, "type", "") == "human" else "Assistant"
        lines.append(f"{role}: {msg.content}")
    return "\n".join(lines)


def classify_intent(state: AgentState, llm: BaseChatModel | None = None) -> dict[str, Any]:
    """Classify the latest user message into policy, leave, balance, or other."""
    user_text = _last_user_text(state)
    draft_context = (
        f"Existing leave draft: leave_type={state.get('leave_type')}, "
        f"start_date={state.get('start_date')}, end_date={state.get('end_date')}"
    )
    messages = [
        SystemMessage(
            content=(
                "Classify the user's HR request into exactly one intent:\n"
                "- 'policy': questions about HR rules, leave policies, remote work, benefits, expenses, or guidelines.\n"
                "- 'leave': requesting/applying for leave, or replying with leave dates/type for a leave request in progress.\n"
                "- 'balance': checking remaining leave balances or status of existing leave requests.\n"
                "- 'other': anything outside HR policies, balances, or leave requests.\n"
                f"{draft_context}"
            )
        ),
        HumanMessage(content=f"Conversation:\n{_recent_conversation_text(state)}\n\nLatest message: {user_text}"),
    ]

    model = (llm or get_llm()).with_structured_output(IntentClassification)
    result = model.invoke(messages)
    intent = result.intent if isinstance(result, IntentClassification) else result["intent"]
    return {
        "intent": intent,
        "sources": [],
        "pending_action": None,
        "needs_clarification": False,
        "needs_escalation": False,
        "escalation_reason": None,
    }


def policy_answer(
    state: AgentState,
    llm: BaseChatModel | None = None,
    store: Chroma | None = None,
) -> dict[str, Any]:
    """Answer policy questions via the role-filtered RAG chain."""
    question = _last_user_text(state)
    res = rag_answer(question, role=state.get("role", "employee"), llm=llm, store=store)
    return {
        "answer": res["answer"],
        "sources": res["sources"],
        "pending_action": None,
        "messages": [AIMessage(content=res["answer"])],
    }


def other_answer(state: AgentState) -> dict[str, Any]:
    """Respond to non-HR / general requests without invoking HR write tools."""
    text = (
        "I can help with company HR policy questions, checking your leave balance and request statuses, "
        "or submitting a leave request. Please let me know which of those you need."
    )
    return {
        "answer": text,
        "sources": [],
        "pending_action": None,
        "messages": [AIMessage(content=text)],
    }


def _db_from_config(config: RunnableConfig | None, fallback: Session | None) -> Session | None:
    if fallback is not None:
        return fallback
    if config:
        return config.get("configurable", {}).get("db")
    return None


def balance_answer(
    state: AgentState,
    config: RunnableConfig | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    """Report the authenticated user's leave balances and existing request statuses."""
    info = get_leave_balance(user_id=state["user_id"], db=_db_from_config(config, db))
    balances = info["balances"]
    requests = info["requests"]

    bal_lines = [
        f"- {k.capitalize()}: {v} day(s)" for k, v in sorted(balances.items())
    ] or ["- No leave balances configured."]

    if requests:
        req_lines = [
            f"- #{r['id']} {r['leave_type']} ({r['start_date']} to {r['end_date']}, {r['days']}d): {r['status']}"
            for r in requests[:5]
        ]
    else:
        req_lines = ["- No leave requests submitted yet."]

    text = (
        "Your current leave balances:\n"
        + "\n".join(bal_lines)
        + "\n\nYour recent leave requests:\n"
        + "\n".join(req_lines)
    )
    return {
        "answer": text,
        "sources": [],
        "pending_action": None,
        "messages": [AIMessage(content=text)],
    }


def collect_leave_details(state: AgentState, llm: BaseChatModel | None = None) -> dict[str, Any]:
    """Extract and validate leave_type, start_date, and end_date, asking if fields are missing."""
    today_str = date.today().isoformat()
    latest_text = _last_user_text(state)
    in_progress = any(
        state.get(k) for k in ("leave_type", "start_date", "end_date")
    )
    context_block = (
        f"Conversation:\n{_recent_conversation_text(state)}\n"
        if in_progress
        else ""
    )
    messages = [
        SystemMessage(
            content=(
                f"Today's date is {today_str}. Extract leave request details from the user's request.\n"
                "Return leave_type (casual, sick, annual, or other if specified), start_date (YYYY-MM-DD), "
                "and end_date (YYYY-MM-DD). Leave unknown fields as null. Do not guess missing dates."
            )
        ),
        HumanMessage(
            content=(
                f"Current known fields: leave_type={state.get('leave_type')}, "
                f"start_date={state.get('start_date')}, end_date={state.get('end_date')}\n"
                f"{context_block}"
                f"Latest message: {latest_text}"
            )
        ),
    ]

    model = (llm or get_llm()).with_structured_output(LeaveDetailsExtraction)
    raw = model.invoke(messages)
    extracted = (
        raw
        if isinstance(raw, LeaveDetailsExtraction)
        else LeaveDetailsExtraction(**raw)
    )

    leave_type = (extracted.leave_type or state.get("leave_type") or "").strip().lower() or None
    start_date = (extracted.start_date or state.get("start_date") or "").strip() or None
    end_date = (extracted.end_date or state.get("end_date") or "").strip() or None

    if extracted.needs_escalation:
        return {
            "leave_type": leave_type,
            "start_date": start_date,
            "end_date": end_date,
            "needs_escalation": True,
            "escalation_reason": extracted.escalation_reason or "Complex leave request escalated to HR Operations.",
            "needs_clarification": False,
        }

    if leave_type and leave_type not in VALID_LEAVE_TYPES:
        return {
            "leave_type": leave_type,
            "start_date": start_date,
            "end_date": end_date,
            "needs_escalation": True,
            "escalation_reason": f"Leave type '{leave_type}' requires HR Operations handling.",
            "needs_clarification": False,
        }

    missing = []
    if not leave_type:
        missing.append("leave type (casual, sick, or annual)")
    if not start_date:
        missing.append("start date (YYYY-MM-DD)")
    if not end_date:
        missing.append("end date (YYYY-MM-DD)")

    if missing:
        prompt = f"To prepare your leave request, please provide: {', '.join(missing)}."
        return {
            "leave_type": leave_type,
            "start_date": start_date,
            "end_date": end_date,
            "needs_clarification": True,
            "needs_escalation": False,
            "answer": prompt,
            "messages": [AIMessage(content=prompt)],
        }

    try:
        days = calculate_leave_days(start_date, end_date)
    except ValueError:
        prompt = (
            "Please provide valid dates in YYYY-MM-DD format with the end date on or after the start date."
        )
        return {
            "leave_type": leave_type,
            "start_date": None,
            "end_date": None,
            "needs_clarification": True,
            "needs_escalation": False,
            "answer": prompt,
            "messages": [AIMessage(content=prompt)],
        }

    if days > 10:
        return {
            "leave_type": leave_type,
            "start_date": start_date,
            "end_date": end_date,
            "days": days,
            "needs_escalation": True,
            "escalation_reason": f"Leave request spans {days} consecutive days (>10 days requires HR Operations).",
            "needs_clarification": False,
        }

    return {
        "leave_type": leave_type,
        "start_date": start_date,
        "end_date": end_date,
        "days": days,
        "needs_clarification": False,
        "needs_escalation": False,
    }


def check_balance(
    state: AgentState,
    config: RunnableConfig | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    """Verify the user has sufficient leave balance and prepare pending confirmation payload."""
    info = get_leave_balance(user_id=state["user_id"], db=_db_from_config(config, db))
    leave_type = state["leave_type"]
    days = state["days"]
    remaining = int(info["balances"].get(leave_type, 0))

    if days > remaining:
        return {
            "remaining_balance": remaining,
            "needs_escalation": True,
            "escalation_reason": (
                f"Requested {days} day(s) of {leave_type} leave exceeds available balance ({remaining} day(s))."
            ),
        }

    idem_key = state.get("idempotency_key") or f"leave-{state['user_id']}-{uuid.uuid4().hex[:12]}"
    pending_action = {
        "type": "submit_leave",
        "leave_type": leave_type,
        "start_date": state["start_date"],
        "end_date": state["end_date"],
        "days": days,
        "remaining_balance": remaining,
    }
    return {
        "remaining_balance": remaining,
        "idempotency_key": idem_key,
        "pending_action": pending_action,
        "needs_escalation": False,
    }


def confirm(state: AgentState) -> dict[str, Any]:
    """Pause for explicit user confirmation; contains no side effects before interrupt()."""
    decision = interrupt(state["pending_action"])
    approved = bool(decision.get("approved")) if isinstance(decision, dict) else bool(decision)

    if approved:
        return {"confirmed": True}

    cancel_msg = "Leave request cancelled. No leave was submitted."
    return {
        "confirmed": False,
        "pending_action": None,
        "leave_type": None,
        "start_date": None,
        "end_date": None,
        "days": None,
        "idempotency_key": None,
        "answer": cancel_msg,
        "messages": [AIMessage(content=cancel_msg)],
    }


def submit(
    state: AgentState,
    config: RunnableConfig | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    """Submit the confirmed leave request idempotently using authenticated user_id."""
    res = submit_leave(
        user_id=state["user_id"],
        leave_type=state["leave_type"],
        start_date=state["start_date"],
        end_date=state["end_date"],
        idempotency_key=state["idempotency_key"],
        db=_db_from_config(config, db),
    )
    msg = (
        f"Leave request #{res['id']} submitted for {res['leave_type']} leave "
        f"({res['start_date']} to {res['end_date']}, {res['days']} day(s)). "
        f"Status: {res['status']} (awaiting manager approval)."
    )
    return {
        "pending_action": None,
        "leave_type": None,
        "start_date": None,
        "end_date": None,
        "days": None,
        "idempotency_key": None,
        "confirmed": None,
        "answer": msg,
        "sources": [],
        "messages": [AIMessage(content=msg)],
    }


def escalate(
    state: AgentState,
    config: RunnableConfig | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    """Create an HR escalation when leave policy requires human HR intervention."""
    reason = state.get("escalation_reason") or "Request requires HR Operations review."
    res = create_escalation(
        user_id=state["user_id"],
        reason=reason,
        leave_type=state.get("leave_type") or "other",
        start_date=state.get("start_date"),
        end_date=state.get("end_date"),
        db=_db_from_config(config, db),
    )
    msg = f"Your request has been escalated to HR Operations (Ref #{res['id']}). Reason: {res['reason']}"
    return {
        "pending_action": None,
        "leave_type": None,
        "start_date": None,
        "end_date": None,
        "days": None,
        "idempotency_key": None,
        "confirmed": None,
        "needs_escalation": False,
        "escalation_reason": None,
        "answer": msg,
        "sources": [],
        "messages": [AIMessage(content=msg)],
    }
