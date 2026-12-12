from functools import lru_cache

from botocore.config import Config
from langchain_aws import ChatBedrockConverse

from app.config import get_settings


@lru_cache
def get_llm() -> ChatBedrockConverse:
    """Return a configured ChatBedrockConverse client using settings/env credentials."""
    settings = get_settings()
    if not settings.bedrock_model_id or not settings.aws_region:
        raise ValueError(
            "BEDROCK_MODEL_ID and AWS_REGION must be configured in backend/.env"
        )
    if not settings.aws_bearer_token_bedrock:
        raise ValueError(
            "AWS_BEARER_TOKEN_BEDROCK must be configured in backend/.env"
        )

    return ChatBedrockConverse(
        model_id=settings.bedrock_model_id,
        region_name=settings.aws_region,
        temperature=0,
        max_retries=3,
        config=Config(retries={"max_attempts": 3, "mode": "standard"}),
    )
