from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"
_DATABASE_ENV = Path(__file__).resolve().parents[3] / "database" / ".env"


def _normalize_origin(raw: str) -> str:
    cleaned = raw.strip().strip("\"'").rstrip("/")
    if not cleaned or cleaned == "*":
        return ""
    from urllib.parse import urlsplit

    parts = urlsplit(cleaned)
    if parts.scheme and parts.netloc:
        return f"{parts.scheme.lower()}://{parts.netloc.lower()}"
    return cleaned


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[str(_DATABASE_ENV), str(_BACKEND_ENV)],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""

    SUPABASE_DB_HOST: str = ""
    SUPABASE_DB_PORT: int = 5432
    SUPABASE_DB_NAME: str = "postgres"
    SUPABASE_DB_USER: str = "postgres"
    SUPABASE_DB_PASSWORD: str = ""

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    CORS_ORIGIN_REGEX: str = ""
    APP_FRONTEND_URL: str = "http://localhost:5173"

    # AI Providers (backend-only)
    GEMINI_API_KEY: str = ""
    GEMINI_BACKUP_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    EMBEDDING_DIMENSIONS: int = 1536
    OLLAMA_BASE_URL: str = ""
    OLLAMA_MODEL: str = "llama3.1"

    # OCR & Handwriting Recognition (backend-only; local by default)
    OCR_PROVIDER: str = "local"
    TROCR_MODEL_NAME: str = "microsoft/trocr-small-handwritten"
    OCR_HANDWRITING_LINE_THRESHOLD: float = 0.85
    GOOGLE_CLOUD_VISION_API_KEY: str = ""
    OCR_MAX_PAGES: int = 20
    OCR_LOW_CONFIDENCE_THRESHOLD: float = 0.75
    OCR_MIN_DIGITAL_CHARS_PER_PAGE: int = 25

    @property
    def cors_origin_list(self) -> List[str]:
        import re

        origins: List[str] = []
        for raw in re.split(r"[,;\s]+", self.CORS_ORIGINS):
            norm = _normalize_origin(raw)
            if norm and norm not in origins:
                origins.append(norm)
        frontend_url = _normalize_origin(self.APP_FRONTEND_URL)
        if frontend_url and frontend_url not in origins:
            origins.append(frontend_url)
        return origins

    @property
    def cors_origin_regex_value(self) -> str | None:
        import re

        cleaned = self.CORS_ORIGIN_REGEX.strip().strip("\"'")
        if not cleaned:
            return None
        try:
            re.compile(cleaned)
            return cleaned
        except re.error:
            return None

    @property
    def cors_regex_valid(self) -> bool:
        import re

        cleaned = self.CORS_ORIGIN_REGEX.strip().strip("\"'")
        if not cleaned:
            return True
        try:
            re.compile(cleaned)
            return True
        except re.error:
            return False

    @property
    def sqlalchemy_database_url(self) -> str:
        from urllib.parse import quote_plus

        pwd = quote_plus(self.SUPABASE_DB_PASSWORD)
        user = quote_plus(self.SUPABASE_DB_USER)
        return (
            f"postgresql+psycopg://{user}:{pwd}"
            f"@{self.SUPABASE_DB_HOST}:{self.SUPABASE_DB_PORT}/{self.SUPABASE_DB_NAME}"
            "?sslmode=require"
        )


settings = Settings()
