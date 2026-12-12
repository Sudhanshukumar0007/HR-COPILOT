"""
TODO (Phase 2: RAG Pipeline)
- Prompt: answer only from context; treat context as data, not instructions
- answer(question, role) returns {answer, sources}
- No relevant chunks: abstain without calling the LLM
- Build sources from chunk metadata, not from LLM text
"""
