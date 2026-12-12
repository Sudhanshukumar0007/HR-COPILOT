import json
from typing import Any

from langchain_chroma import Chroma
from langchain_core.tools import BaseTool, tool
from sqlalchemy.orm import Session

from app.rag.retriever import retrieve
from app.tools import hr_api

READ_TOOL_NAMES = {"get_leave_balance", "list_my_requests", "search_policy"}
WRITE_TOOL_NAMES = {"apply_leave", "cancel_leave", "create_hr_ticket"}


def build_employee_tools(
    user_id: int,
    role: str,
    db: Session | None = None,
    store: Chroma | None = None,
) -> list[BaseTool]:
    """Bind employee HR tools with server-verified user_id and role."""

    @tool
    def get_leave_balance() -> str:
        """Get the logged-in user's remaining leave balances by type (casual, sick, annual)."""
        info = hr_api.get_leave_balance(user_id=user_id, db=db)
        return json.dumps({"balances": info["balances"]})

    @tool
    def list_my_requests() -> str:
        """List the logged-in user's own leave requests, statuses, reasons, and manager remarks."""
        reqs = hr_api.list_my_requests(user_id=user_id, db=db)
        return json.dumps({"requests": reqs[:10]})

    @tool
    def search_policy(query: str) -> str:
        """Search company HR policy documents for rules on leave, remote work, benefits, or guidelines."""
        chunks = retrieve(query, role=role, store=store)
        if not chunks:
            return json.dumps({"matches": [], "sources": []})
        matches = []
        sources = []
        seen: set[tuple[str, str]] = set()
        for doc in chunks:
            meta = doc.metadata or {}
            source = str(meta.get("source", "unknown"))
            section = str(meta.get("section", "General"))
            matches.append(
                {
                    "source": source,
                    "section": section,
                    "content": doc.page_content,
                }
            )
            key = (source, section)
            if key not in seen:
                seen.add(key)
                sources.append({"source": source, "section": section})
        return json.dumps({"matches": matches, "sources": sources})

    @tool
    def apply_leave(
        leave_type: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        reason: str | None = None,
    ) -> str:
        """Start a leave application for the logged-in user. Leave unknown fields as null; never invent dates or reasons."""
        return json.dumps(
            {
                "action": "apply_leave",
                "leave_type": leave_type,
                "start_date": start_date,
                "end_date": end_date,
                "reason": reason,
            }
        )

    @tool
    def cancel_leave(request_id: int | None = None) -> str:
        """Cancel one of the logged-in user's own pending leave requests by request_id."""
        return json.dumps({"action": "cancel_leave", "request_id": request_id})

    @tool
    def create_hr_ticket(
        subject: str | None = None,
        description: str | None = None,
    ) -> str:
        """Create an HR Operations support ticket or escalation for special requests."""
        return json.dumps(
            {
                "action": "create_hr_ticket",
                "subject": subject,
                "description": description,
            }
        )

    return [
        get_leave_balance,
        list_my_requests,
        search_policy,
        apply_leave,
        cancel_leave,
        create_hr_ticket,
    ]


def tool_schemas_exclude_identity(tools: list[BaseTool]) -> bool:
    """Verify no tool exposes user_id or role parameters to the LLM."""
    for t in tools:
        schema = t.args_schema.model_json_schema() if t.args_schema else {}
        props = schema.get("properties", {})
        if "user_id" in props or "role" in props:
            return False
    return True
