from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Repository root: .../research-pilot
BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # ------------------------------------------------------------------
    # App
    # ------------------------------------------------------------------
    app_name: str = "ResearchPilot"
    app_env: str = "development"
    log_level: str = "INFO"

    # ------------------------------------------------------------------
    # LLM providers
    # ------------------------------------------------------------------
    groq_api_key: SecretStr | None = None
    cerebras_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:1b"

    llm_router_model: str = "groq/openai/gpt-oss-20b"
    llm_synth_model: str = "groq/openai/gpt-oss-120b"
    llm_judge_model: str = "groq/openai/gpt-oss-20b"

    # ------------------------------------------------------------------
    # Local embedding and reranking models (CPU)
    # ------------------------------------------------------------------
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    embedding_batch_size: int = 16
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # ------------------------------------------------------------------
    # Qdrant
    # ------------------------------------------------------------------
    qdrant_mode: Literal["server", "local"] = "server"
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "arxiv_papers"

    # ------------------------------------------------------------------
    # Database
    # ------------------------------------------------------------------
    database_url: str = "sqlite+aiosqlite:///./data/app.db"

    # ------------------------------------------------------------------
    # Cache
    # ------------------------------------------------------------------
    cache_backend: Literal["sqlite", "redis"] = "sqlite"
    semantic_cache_threshold: float = 0.93
    semantic_cache_ttl_seconds: int = 86_400

    # ------------------------------------------------------------------
    # Observability
    # ------------------------------------------------------------------
    enable_tracing: bool = False
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "https://cloud.langfuse.com"

    # ------------------------------------------------------------------
    # API security
    # ------------------------------------------------------------------
    api_key: SecretStr = SecretStr("change-me")
    rate_limit_per_minute: int = 20

    # ------------------------------------------------------------------
    # Paths
    # ------------------------------------------------------------------
    data_dir: Path = Path("data")
    papers_dir: Path = Path("data/papers")
    indexes_dir: Path = Path("data/indexes")

    # ------------------------------------------------------------------
    # Pydantic settings configuration
    # ------------------------------------------------------------------
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # Validators
    # ------------------------------------------------------------------
    @field_validator(
        "groq_api_key",
        "cerebras_api_key",
        "openrouter_api_key",
        "langfuse_public_key",
        "langfuse_secret_key",
        mode="before",
    )
    @classmethod
    def empty_secret_to_none(cls, value: object) -> object:
        """Treat blank .env values (KEY=) as missing keys."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        level = value.upper()
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if level not in allowed:
            raise ValueError(f"log_level must be one of {sorted(allowed)}")
        return level

    @field_validator("embedding_dim")
    @classmethod
    def validate_embedding_dim(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("embedding_dim must be positive")
        return value

    @field_validator("embedding_batch_size")
    @classmethod
    def validate_batch_size(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("embedding_batch_size must be positive")
        return value

    @field_validator("semantic_cache_threshold")
    @classmethod
    def validate_cache_threshold(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("semantic_cache_threshold must be between 0 and 1")
        return value

    @field_validator("semantic_cache_ttl_seconds")
    @classmethod
    def validate_cache_ttl(cls, value: int) -> int:
        if value < 0:
            raise ValueError("semantic_cache_ttl_seconds cannot be negative")
        return value

    @field_validator("rate_limit_per_minute")
    @classmethod
    def validate_rate_limit(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("rate_limit_per_minute must be positive")
        return value

    @field_validator("data_dir", "papers_dir", "indexes_dir", mode="after")
    @classmethod
    def resolve_paths(cls, value: Path, info: ValidationInfo) -> Path:
        """Resolve relative paths against the repository root."""
        if not value.is_absolute():
            value = BASE_DIR / value
        return value.resolve()

    # ------------------------------------------------------------------
    # Convenience properties
    # ------------------------------------------------------------------
    @property
    def is_development(self) -> bool:
        return self.app_env.lower() == "development"

    @property
    def has_groq(self) -> bool:
        return bool(
            self.groq_api_key
            and self.groq_api_key.get_secret_value().strip()
        )

    @property
    def has_tracing(self) -> bool:
        return bool(
            self.enable_tracing
            and self.langfuse_public_key
            and self.langfuse_secret_key
            and self.langfuse_public_key.get_secret_value().strip()
            and self.langfuse_secret_key.get_secret_value().strip()
        )

    def ensure_directories(self) -> None:
        """Create data directories if they do not exist."""
        for path in (self.data_dir, self.papers_dir, self.indexes_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance (read .env only once)."""
    return Settings()


settings = get_settings()

