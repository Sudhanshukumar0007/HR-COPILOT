"""
TODO (Phase 4: Agentic Workflow)
- require_manager dependency: 403 for employees
- GET /manager/requests lists pending requests
- POST /manager/requests/{id}/decision with approve or reject
- Only pending requests can be decided (409 otherwise)
- Deduct balance on approve, once, in one transaction; audit every decision
"""
