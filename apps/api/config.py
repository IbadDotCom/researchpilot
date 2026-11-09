from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    # Qdrant
    qdrant_url: str = "http://localhost:6333"
    
    # Redis
    redis_url: str = "redis://localhost:6379"
    
    # Database
    database_url: str = "postgresql+asyncpg://researchpilot:researchpilot@localhost:5432/researchpilot"
    
    # LLM
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    
    # Langfuse
    langfuse_public_key: Optional[str] = None
    langfuse_secret_key: Optional[str] = None
    langfuse_host: str = "http://localhost:3000"
    
    # App
    app_name: str = "ResearchPilot"
    app_env: str = "development"
    log_level: str = "info"
    
    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()