"""Application configuration.

All configuration is read from environment variables (and a ``.env`` file when
present) using :class:`pydantic_settings.BaseSettings`. No secret values are
ever hardcoded.
"""

from functools import lru_cache
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings.

    Populated from environment variables. See ``.env.example`` for the full
    list of supported variables and placeholder values.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # -------------------------------------------------------------------------
    # Application
    # -------------------------------------------------------------------------
    APP_NAME: str = "Natural Language Database Assistant"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    SECRET_KEY: str = Field(default="dev-secret-change-me", description="Application secret key")
    ENCRYPTION_KEY: Optional[str] = Field(
        default=None,
        description="Base64-encoded 32-byte key used to encrypt connection credentials at rest",
    )
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # -------------------------------------------------------------------------
    # Metadata database (application metadata, not customer MySQL data)
    # -------------------------------------------------------------------------
    DATABASE_URL: str = Field(
        default="sqlite:///./metadata.db",
        description="SQLAlchemy URL for the application metadata database",
    )

    # -------------------------------------------------------------------------
    # MySQL target connections (default connection used when none specified)
    # -------------------------------------------------------------------------
    MYSQL_HOST: Optional[str] = None
    MYSQL_PORT: int = 3306
    MYSQL_USER: Optional[str] = None
    MYSQL_PASSWORD: Optional[str] = None
    MYSQL_DATABASE: Optional[str] = None

    # -------------------------------------------------------------------------
    # Qwen / Kaggle LLM provider
    # -------------------------------------------------------------------------
    QWEN_API_BASE_URL: Optional[str] = Field(
        default=None,
        description="Kaggle model inference endpoint (OpenAI-compatible chat completions)",
    )
    QWEN_API_KEY: Optional[str] = None
    QWEN_MODEL_NAME: str = Field(default="Qwen3-8B-AWQ", description="Model name used for inference")
    QWEN_TIMEOUT_SECONDS: int = 60
    QWEN_MAX_RETRIES: int = 2
    QWEN_RETRY_BACKOFF_SECONDS: float = 1.0
    USE_MOCK_LLM: bool = Field(
        default=True,
        description="Use a mock LLM provider when the real Kaggle endpoint is not configured",
    )

    # -------------------------------------------------------------------------
    # Embeddings (multilingual MiniLM) and FAISS
    # -------------------------------------------------------------------------
    EMBEDDING_MODEL: str = Field(
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        description="Sentence-Transformers embedding model name",
    )
    EMBEDDING_DIMENSION: int = Field(default=384, description="Expected embedding dimension")
    FAISS_INDEX_DIR: str = Field(default="./faiss_indexes", description="Directory for persisted FAISS indexes")
    USE_MOCK_EMBEDDINGS: bool = Field(
        default=False,
        description="Use deterministic local embeddings instead of the configured sentence-transformers model",
    )

    # -------------------------------------------------------------------------
    # Security / policy
    # -------------------------------------------------------------------------
    PROTECTED_DATABASES: str = Field(
        default="mysql,information_schema,performance_schema,sys",
        description="Comma-separated list of databases that must never be dropped",
    )
    MAX_IDENTIFIER_LENGTH: int = 64
    DEFAULT_QUERY_LIMIT: int = 1000
    QUERY_TIMEOUT_SECONDS: int = 30
    CONFIRMATION_TOKEN_TTL_SECONDS: int = 600

    # -------------------------------------------------------------------------
    # CORS
    # -------------------------------------------------------------------------
    CORS_ORIGINS: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")


@lru_cache()
def get_settings() -> Settings:
    return Settings()


@lru_cache()
def get_protected_databases() -> List[str]:
    settings = get_settings()
    return [name.strip().lower() for name in settings.PROTECTED_DATABASES.split(",") if name.strip()]
