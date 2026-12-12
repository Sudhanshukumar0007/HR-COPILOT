from functools import lru_cache

from langchain_groq import ChatGroq

from app.config import get_settings


@lru_cache
def get_llm() -> ChatGroq:
    """Return a configured ChatGroq client using GROQ_API_KEY from backend/.env."""
    settings = get_settings()
    if not settings.groq_api_key:
        raise ValueError("GROQ_API_KEY must be configured in backend/.env")
    if not settings.groq_model_id:
        raise ValueError("GROQ_MODEL_ID must be configured in backend/.env")

    return ChatGroq(
        model_name=settings.groq_model_id,
        groq_api_key=settings.groq_api_key,
        temperature=0,
        max_retries=3,
    )
