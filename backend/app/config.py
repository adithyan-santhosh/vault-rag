from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "VaultRAG"
    app_env: str = "development"

    # Database DSNs
    database_url: str = "postgresql://app_user:app_user_dev_password@localhost:5432/vaultrag"
    admin_database_url: str = "postgresql://postgres:postgres_dev_password@localhost:5432/vaultrag"
    app_db_user: str = "app_user"
    app_db_password: str = "app_user_dev_password"

    # JWT
    jwt_secret: str = "vaultrag-dev-secret-change-in-production-min-32-chars"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    # Demo flags (disable in strict production)
    demo_mode: bool = True
    demo_show_filter_stats: bool = True
    auto_seed_demo_data: bool = True

    # Providers
    embedding_provider: Literal["local", "openai", "gemini"] = "local"
    llm_provider: Literal["local", "openai", "gemini"] = "local"
    embedding_dim: int = 384

    openai_api_key: str = ""
    openai_embedding_model: str = "text-embedding-3-small"
    openai_chat_model: str = "gpt-4o-mini"

    gemini_api_key: str = ""
    gemini_embedding_model: str = "text-embedding-004"
    gemini_chat_model: str = "gemini-2.0-flash"

    # Chunking
    chunk_size: int = 700
    chunk_overlap: int = 120

    # Retrieval defaults
    default_top_k: int = 5
    max_top_k: int = 20
    default_min_similarity: float = 0.08

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
