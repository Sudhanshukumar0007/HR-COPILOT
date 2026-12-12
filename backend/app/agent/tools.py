import json

from langchain_chroma import Chroma
from langchain_core.tools import BaseTool, tool
from sqlalchemy.orm import Session

from app.rag.retriever import retrieve
from app.tools import hr_api

EMPLOYEE_READ_TOOL_NAMES = {"get_leave_balance", "list_my_requests", "search_policy"}
EMPLOYEE_WRITE_TOOL_NAMES = {"apply_leave", "cancel_leave", "create_hr_ticket"}

MANAGER_READ_TOOL_NAMES = {"list_pending"}
MANAGER_WRITE_TOOL_NAMES = {"decide_leave", "add_employee", "deactivate_employee"}

READ_TOOL_NAMES = EMPLOYEE_READ_TOOL_NAMES | MANAGER_READ_TOOL_NAMES
WRITE_TOOL_NAMES = EMPLOYEE_WRITE_TOOL_NAMES | MANAGER_WRITE_TOOL_NAMES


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


def build_manager_tools(
    user_id: int,
    role: str,
    db: Session | None = None,
) -> list[BaseTool]:
    """Bind manager-only tools; returns [] for non-managers and checks role inside each tool."""
    if role != "manager":
        return []

    @tool
    def list_pending() -> str:
        """List all pending employee leave requests awaiting manager approval."""
        if role != "manager":
            raise PermissionError("Manager role required")
        rows = hr_api.list_pending_requests(actor_role=role, db=db)
        serialized = [
            {
                "id": r["id"],
                "employee_username": r["employee_username"],
                "employee_name": r["employee_name"],
                "leave_type": r["leave_type"],
                "start_date": r["start_date"],
                "end_date": r["end_date"],
                "days": r["days"],
                "reason": r["reason"],
                "status": r["status"],
            }
            for r in rows
        ]
        return json.dumps({"pending_requests": serialized})

    @tool
    def decide_leave(
        request_id: int,
        decision: str,
        remark: str = "",
    ) -> str:
        """Approve or reject a pending employee leave request (remark is required for reject)."""
        if role != "manager":
            raise PermissionError("Manager role required")
        return json.dumps(
            {
                "action": "decide_leave",
                "request_id": request_id,
                "decision": decision,
                "remark": remark,
            }
        )

    @tool
    def add_employee(
        username: str | None = None,
        full_name: str | None = None,
        employee_role: str = "employee",
    ) -> str:
        """Open the secure Add Employee form for the manager. Never ask for passwords in chat."""
        if role != "manager":
            raise PermissionError("Manager role required")
        return json.dumps(
            {
                "action": "add_employee",
                "username": username,
                "full_name": full_name,
                "role": employee_role,
            }
        )

    @tool
    def deactivate_employee(
        username: str | None = None,
        target_user_id: int | None = None,
    ) -> str:
        """Deactivate an employee account by username or user ID (cancels pending requests)."""
        if role != "manager":
            raise PermissionError("Manager role required")
        return json.dumps(
            {
                "action": "deactivate_employee",
                "username": username,
                "target_user_id": target_user_id,
            }
        )

    return [list_pending, decide_leave, add_employee, deactivate_employee]


def build_tools_for_user(
    user_id: int,
    role: str,
    db: Session | None = None,
    store: Chroma | None = None,
) -> list[BaseTool]:
    """Return tools authorized for the authenticated user's role."""
    tools = build_employee_tools(user_id=user_id, role=role, db=db, store=store)
    if role == "manager":
        tools.extend(build_manager_tools(user_id=user_id, role=role, db=db))
    return tools


def tool_schemas_exclude_identity(tools: list[BaseTool]) -> bool:
    """Verify no tool exposes actor user_id, role, or password fields to the LLM."""
    for t in tools:
        schema = t.args_schema.model_json_schema() if t.args_schema else {}
        props = schema.get("properties", {})
        if "user_id" in props or "role" in props or "password" in props:
            return False
    return True
