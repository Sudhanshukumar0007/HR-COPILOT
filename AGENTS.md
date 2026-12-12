# Agent Instructions

Read this file, then GUIDE.md, then the last entries of PROJECT_LOG.md before doing anything.

## Project
Enterprise HR Copilot: agentic RAG assistant for HR policy questions and a confirmed leave workflow.

## Work loop (every step)
1. Find the next unchecked step in GUIDE.md.
2. Log a START entry in PROJECT_LOG.md.
3. Read the target file's TODO notes, then implement only that step.
4. Run it and verify.
5. Log a DONE, FAILED or BLOCKED entry.
6. Tick the box in GUIDE.md only if it was verified.

## Hard rules
1. Log ALL work and EVERY execution (commands, installs, tests, scripts) with its result. No log, not done.
2. Follow GUIDE.md in order. Never skip a step or start a phase before the previous one passes its checks.
3. Stick to the plan. No new features, libraries or restructuring without human approval; record the approval in the log.
4. If anything is unclear, stop, log BLOCKED and ask. Do not guess.
5. Never claim something works without running it.
6. The log is append-only. Never edit or delete old entries.
7. Never commit or log secrets, tokens, passwords or .env contents.
8. Use only made-up HR data. The HR system is a mock API. The LLM uses Groq (switched from Amazon Bedrock per user approval).
9. No HR write action without explicit user confirmation. Identity and role come from the login token, never from the LLM or request body.
10. Never delete or weaken a test to make it pass.
11. One agent works on one step at a time.
12. If the humans are writing the code themselves, explain and review; do not write it for them unless asked.
