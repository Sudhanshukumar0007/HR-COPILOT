import re

from sqlalchemy.orm import Session

from app.db import AuditLog, SessionLocal

_REDACT_PATTERN = re.compile(
    r"(password|token|secret|authorization|bearer)\s*[:=]\s*\S+",
    flags=re.IGNORECASE,
)


def _sanitize_detail(detail: str) -> str:
    cleaned = _REDACT_PATTERN.sub(r"\1=[REDACTED]", detail or "")
    cleaned = " ".join(cleaned.split())
    return cleaned[:240]


def log_event(
    user_id: int | None,
    action: str,
    detail: str = "",
    db: Session | None = None,
) -> None:
    """Persist an audit log row without storing passwords, tokens, or long sensitive text."""
    safe_detail = _sanitize_detail(detail)
    if db is not None:
        db.add(AuditLog(user_id=user_id, action=action, detail=safe_detail))
        db.commit()
        return

    with SessionLocal() as session:
        session.add(AuditLog(user_id=user_id, action=action, detail=safe_detail))
        session.commit()
