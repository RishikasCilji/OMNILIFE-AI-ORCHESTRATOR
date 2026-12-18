"""Application configuration.

All settings are read from environment variables (or a local ``.env`` file)
via pydantic-settings. Sensible demo defaults let the system run with no setup.
"""
from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", case_sensitive=True
    )

    # ---- App ----
    APP_NAME: str = "OMNILIFE AI Orchestrator"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_PREFIX: str = "/api"

    # ---- Database ----
    # Default: local SQLite (zero setup). Docker uses PostgreSQL.
    DATABASE_URL: str = "sqlite:///./omnilife.db"

    # ---- Security / Auth ----
    JWT_SECRET: str = "change-me-in-production-use-a-long-random-string"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    ENCRYPTION_KEY: str = ""  # Fernet key; derived from JWT_SECRET when blank

    # ---- CORS ----
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # ---- LLM (optional) ----
    LLM_PROVIDER: str = "none"  # none | anthropic
    LLM_API_KEY: str = ""
    # Default to the most capable model; switch to claude-sonnet-5 / claude-haiku-4-5
    # in .env for lower cost. Only used when LLM_PROVIDER != "none".
    LLM_MODEL: str = "claude-opus-5"
    LLM_MAX_TOKENS: int = 1024

    # ---- Vector DB / RAG ----
    VECTOR_BACKEND: str = "auto"  # auto | chroma | keyword
    VECTOR_DB_PATH: str = "./data/vector_store"
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"

    # ---- Uploads / KYC ----
    UPLOAD_DIR: str = "./data/uploads"
    MAX_UPLOAD_MB: int = 10
    # Document formats accepted by the KYC pipeline (validated by extension + magic
    # bytes). The effective list is this set intersected with what the installed
    # extraction libraries can genuinely process (see extraction.available_extensions).
    ALLOWED_UPLOAD_EXTENSIONS: str = (
        "pdf,docx,xlsx,xls,csv,txt,tsv,png,jpg,jpeg,tiff,tif,bmp,webp,gif"
    )
    # Max hours an unreadable raw upload (kept encrypted for a retry) or the
    # encrypted extracted text (kept for type correction) may be retained.
    UPLOAD_RETENTION_HOURS: int = 24

    # ---- Confidence thresholds ----
    CONFIDENCE_HIGH: float = 0.90
    CONFIDENCE_MODERATE: float = 0.70
    HUMAN_REVIEW_THRESHOLD: float = 0.70

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def allowed_extensions_set(self) -> set:
        return {e.strip().lower() for e in self.ALLOWED_UPLOAD_EXTENSIONS.split(",") if e.strip()}

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
