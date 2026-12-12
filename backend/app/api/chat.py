from fastapi import APIRouter

from app.rag.chain import answer
from app.schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    """Answer an HR policy question (employee role fixed until Phase 3 auth)."""
    result = answer(payload.message, role="employee")
    return ChatResponse(
        answer=result["answer"],
        sources=result["sources"],
        pending_action=None,
    )
