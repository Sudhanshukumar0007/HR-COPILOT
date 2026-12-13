from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

# Load .env into os.environ before SDK clients initialize.
load_dotenv(ENV_FILE)


class Settings(BaseSettings):
    """Application settings loaded from backend/.env."""

    groq_api_key: str = ""
    groq_model_id: str = "openai/gpt-oss-120b"
    aws_bearer_token_bedrock: str = ""
    aws_region: str = ""
    bedrock_model_id: str = ""
    jwt_secret: str = ""
    database_url: str = "sqlite:///./hr.db"
    chroma_dir: str = "./chroma_db"
    frontend_origin: str = "http://localhost:5173"
    embedding_provider: str = "local"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    gemini_api_key: str = ""
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = 768

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
