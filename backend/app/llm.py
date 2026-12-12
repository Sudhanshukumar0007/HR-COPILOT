"""
TODO (Phase 2: RAG Pipeline)
- get_llm() returns ChatBedrockConverse (langchain_aws) with BEDROCK_MODEL_ID and AWS_REGION
- The API key is read from AWS_BEARER_TOKEN_BEDROCK; never put it in code
- temperature 0, retries set
- Pick a model that supports tool use (needed for structured output)
- Test with one small call before building the chain
"""
