from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.audit import log_event
from app.db import User, get_db
from app.rag.chain import answer
from app.schemas import ChatRequest, ChatResponse
from app.security import get_current_user

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Answer an HR policy question using the authenticated user's role."""
    result = answer(payload.message, role=current_user.role)
    log_event(
        user_id=current_user.id,
        action="chat_query",
        detail=f"role={current_user.role} thread_id={payload.thread_id or 'none'} sources={len(result['sources'])}",
        db=db,
    )
    return ChatResponse(
        answer=result["answer"],
        sources=result["sources"],
        pending_action=None,
    )
