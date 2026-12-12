"""
TODO (Phase 4: Agentic Workflow)
- classify_intent (structured output: policy, leave, balance, other)
- policy_answer (reuse rag.chain)
- collect_leave_details (ask for missing fields, validate dates)
- balance intent also reports the status of the user's own requests
- check_balance; confirm (interrupt()); submit; escalate
- A node restarts on resume, so put no side effects before interrupt()
"""
