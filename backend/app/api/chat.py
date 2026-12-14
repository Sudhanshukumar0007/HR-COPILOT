import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.agent.graph import (
    ThreadAccessError,
    confirm_chat_action,
    run_chat_turn,
    submit_chat_form,
)
from app.audit import log_event
from app.db import User, get_db
from app.schemas import ChatRequest, ChatResponse, ConfirmRequest, FormSubmitRequest
from app.security import get_current_user

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Run one turn of the LangGraph HR Copilot workflow for the authenticated user."""
    thread_id = payload.thread_id or f"thread-{current_user.id}-{uuid.uuid4().hex[:8]}"
    try:
        result = run_chat_turn(
            user_id=current_user.id,
            role=current_user.role,
            message=payload.message,
            thread_id=thread_id,
            db=db,
        )
    except ThreadAccessError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for this conversation thread",
        )

    log_event(
        user_id=current_user.id,
        action="chat_turn",
        detail=(
            f"role={current_user.role} thread_id={thread_id} "
            f"pending={bool(result['pending_action'])} ui={bool(result.get('ui'))}"
        ),
        db=db,
    )
    db.commit()
    return ChatResponse(
        answer=result["answer"],
        sources=result["sources"],
        pending_action=result["pending_action"],
        ui=result.get("ui"),
        trace=result.get("trace", []),
        verification_status=result.get("verification_status"),
        answer_source=result.get("answer_source"),
    )


@router.post("/chat/form", response_model=ChatResponse)
def chat_form(
    payload: FormSubmitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Submit or cancel an interactive form on a conversation thread."""
    try:
        result = submit_chat_form(
            user_id=current_user.id,
            thread_id=payload.thread_id,
            values=payload.values,
            cancelled=payload.cancelled,
            db=db,
        )
    except ThreadAccessError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for this conversation thread",
        )

    log_event(
        user_id=current_user.id,
        action="chat_form",
        detail=f"thread_id={payload.thread_id} action={payload.action} cancelled={payload.cancelled}",
        db=db,
    )
    db.commit()
    return ChatResponse(
        answer=result["answer"],
        sources=result["sources"],
        pending_action=result["pending_action"],
        ui=result.get("ui"),
        trace=result.get("trace", []),
        verification_status=result.get("verification_status"),
        answer_source=result.get("answer_source"),
    )


@router.post("/chat/confirm", response_model=ChatResponse)
def chat_confirm(
    payload: ConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Confirm or cancel a pending leave/ticket action on a conversation thread."""
    try:
        result = confirm_chat_action(
            user_id=current_user.id,
            thread_id=payload.thread_id,
            approved=payload.approved,
            db=db,
        )
    except ThreadAccessError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for this conversation thread",
        )

    log_event(
        user_id=current_user.id,
        action="chat_confirm",
        detail=f"thread_id={payload.thread_id} approved={payload.approved}",
        db=db,
    )
    db.commit()
    return ChatResponse(
        answer=result["answer"],
        sources=result["sources"],
        pending_action=result["pending_action"],
        ui=result.get("ui"),
        trace=result.get("trace", []),
        verification_status=result.get("verification_status"),
        answer_source=result.get("answer_source"),
    )
