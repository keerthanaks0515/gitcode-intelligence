"""Environment-driven application configuration."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

# Load backend/.env for local non-Docker development without overriding real env vars.
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_ENV_FILE = _BACKEND_DIR / ".env"
if _ENV_FILE.exists():
    load_dotenv(dotenv_path=_ENV_FILE, override=False)


def normalize_database_url(raw_url: str) -> str:
    """Convert postgresql:// or postgres:// URLs to postgresql+psycopg:// preserving query params."""
    url = raw_url.strip()
    if not url:
        return ""
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    if scheme in {"postgres", "postgresql"}:
        # Preserve host, port, path, and query parameters (such as sslmode=require).
        query = urlencode(parse_qsl(parsed.query, keep_blank_values=True))
        return urlunparse(
            ("postgresql+psycopg", parsed.netloc, parsed.path, parsed.params, query, parsed.fragment)
        )
    return url


def database_identity(raw_url: str) -> tuple[str, str, int | None, str]:
    """Return a non-secret identity tuple (dialect, host, port, db_name) for safety comparisons."""
    normalized = normalize_database_url(raw_url)
    parsed = urlparse(normalized)
    dialect = parsed.scheme.split("+")[0].lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if dialect == "postgresql" and port is None:
        port = 5432
    db_path = parsed.path.strip("/").lower()
    return (dialect, host, port, db_path)


def _parse_bool(raw: str | None, *, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError("Boolean environment value must be one of true/false/1/0/yes/no/on/off.")


def _parse_cors_origins(raw: str | None) -> list[str]:
    if not raw or not raw.strip():
        return [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    value = raw.strip()
    if value.startswith("["):
        parsed = json.loads(value)
        if not isinstance(parsed, list):
            raise ValueError("CORS_ORIGINS JSON value must be a list of origin strings.")
        origins = [str(item).strip() for item in parsed if str(item).strip()]
    else:
        origins = [origin.strip() for origin in value.split(",") if origin.strip()]
    if "*" in origins:
        raise ValueError("Wildcard '*' is not allowed in CORS_ORIGINS; specify explicit origins.")
    return origins


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"


class Settings(BaseModel):
    """Validated runtime settings sourced from environment variables."""

    app_name: str = Field(default="GitCode Intelligence")
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")
    api_v1_prefix: str = Field(default="/api/v1")
    database_url: str = Field(default="")
    test_database_url: str = Field(default="")
    cors_origins: list[str] = Field(default_factory=list)
    writes_enabled: bool = Field(default=False)
    static_dir: str = Field(default="")
    github_api_timeout_seconds: float = Field(default=15.0, ge=1.0, le=60.0)
    analysis_max_files: int = Field(default=500, ge=10, le=5000)
    analysis_max_file_bytes: int = Field(default=200000, ge=1024, le=1000000)
    analysis_max_inspected_files: int = Field(default=25, ge=1, le=100)
    ai_enabled: bool = Field(default=False)
    ai_provider: str = Field(default="gemini")
    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default=DEFAULT_GEMINI_MODEL)
    embedding_provider: str = Field(default="gemini")
    embedding_model: str = Field(default=DEFAULT_EMBEDDING_MODEL)
    embedding_dimensions: int = Field(default=768, ge=64, le=3072)
    ai_request_timeout: float = Field(default=30.0, ge=1.0, le=120.0)
    ai_max_output_tokens: int = Field(default=1024, ge=64, le=8192)
    ai_chunk_size: int = Field(default=1500, ge=200, le=8000)
    ai_chunk_overlap: int = Field(default=200, ge=0, le=1000)
    ai_top_k: int = Field(default=8, ge=1, le=30)
    ai_max_context_chars: int = Field(default=16000, ge=1000, le=100000)
    ai_embedding_rpm_limit: int = Field(default=50, ge=1, le=600)
    ai_embedding_max_concurrency: int = Field(default=1, ge=1, le=10)
    ai_embedding_retry_max_attempts: int = Field(default=5, ge=1, le=10)
    ai_embedding_retry_base_seconds: float = Field(default=2.0, ge=0.1, le=60.0)
    ai_embedding_batch_size: int = Field(default=20, ge=1, le=100)
    graph_max_files: int = Field(default=80, ge=5, le=500)
    graph_max_nodes: int = Field(default=1000, ge=50, le=5000)
    graph_max_edges: int = Field(default=2500, ge=50, le=10000)
    quality_max_files: int = Field(default=100, ge=1, le=1000)
    quality_ruff_timeout_seconds: float = Field(default=30.0, ge=1.0, le=180.0)
    quality_cc_high_threshold: int = Field(default=21, ge=2, le=200)
    quality_cc_medium_threshold: int = Field(default=11, ge=1, le=100)
    quality_mi_high_threshold: float = Field(default=20.0, ge=0.0, le=100.0)
    quality_mi_medium_threshold: float = Field(default=50.0, ge=0.0, le=100.0)

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_prefix(cls, value: str) -> str:
        prefix = value.strip().rstrip("/")
        if not prefix.startswith("/"):
            raise ValueError("API_V1_PREFIX must start with '/'.")
        return prefix

    @field_validator("database_url", "test_database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        return normalize_database_url(value) if value else ""

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() in {"prod", "production"}

    @property
    def is_database_configured(self) -> bool:
        return bool(self.database_url.strip())

    @property
    def resolved_static_dir(self) -> Path | None:
        if not self.static_dir.strip():
            return None
        return Path(self.static_dir.strip()).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings loaded from environment variables."""
    app_env = os.getenv("APP_ENV", "development").strip()
    is_prod = app_env.lower() in {"prod", "production"}
    # WRITES_ENABLED strictly defaults to False in production.
    default_writes = not is_prod

    return Settings(
        app_name=os.getenv("APP_NAME", "GitCode Intelligence"),
        app_env=app_env,
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        api_v1_prefix=os.getenv("API_V1_PREFIX", "/api/v1"),
        database_url=os.getenv("DATABASE_URL", ""),
        test_database_url=os.getenv("TEST_DATABASE_URL", ""),
        cors_origins=_parse_cors_origins(os.getenv("CORS_ORIGINS")),
        writes_enabled=_parse_bool(os.getenv("WRITES_ENABLED"), default=default_writes),
        static_dir=os.getenv("STATIC_DIR", ""),
        github_api_timeout_seconds=float(os.getenv("GITHUB_API_TIMEOUT_SECONDS", "15.0")),
        analysis_max_files=int(os.getenv("ANALYSIS_MAX_FILES", "500")),
        analysis_max_file_bytes=int(os.getenv("ANALYSIS_MAX_FILE_BYTES", "200000")),
        analysis_max_inspected_files=int(os.getenv("ANALYSIS_MAX_INSPECTED_FILES", "25")),
        ai_enabled=_parse_bool(os.getenv("AI_ENABLED"), default=False),
        ai_provider=os.getenv("AI_PROVIDER", "gemini").strip().lower(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip(),
        embedding_provider=os.getenv("EMBEDDING_PROVIDER", "gemini").strip().lower(),
        embedding_model=os.getenv("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL).strip(),
        embedding_dimensions=int(os.getenv("EMBEDDING_DIMENSIONS", "768")),
        ai_request_timeout=float(os.getenv("AI_REQUEST_TIMEOUT", "30.0")),
        ai_max_output_tokens=int(os.getenv("AI_MAX_OUTPUT_TOKENS", "1024")),
        ai_chunk_size=int(os.getenv("AI_CHUNK_SIZE", "1500")),
        ai_chunk_overlap=int(os.getenv("AI_CHUNK_OVERLAP", "200")),
        ai_top_k=int(os.getenv("AI_TOP_K", "8")),
        ai_max_context_chars=int(os.getenv("AI_MAX_CONTEXT_CHARS", "16000")),
        ai_embedding_rpm_limit=int(os.getenv("AI_EMBEDDING_RPM_LIMIT", "50")),
        ai_embedding_max_concurrency=int(os.getenv("AI_EMBEDDING_MAX_CONCURRENCY", "1")),
        ai_embedding_retry_max_attempts=int(os.getenv("AI_EMBEDDING_RETRY_MAX_ATTEMPTS", "5")),
        ai_embedding_retry_base_seconds=float(os.getenv("AI_EMBEDDING_RETRY_BASE_SECONDS", "2.0")),
        ai_embedding_batch_size=int(os.getenv("AI_EMBEDDING_BATCH_SIZE", "20")),
        graph_max_files=int(os.getenv("GRAPH_MAX_FILES", "80")),
        graph_max_nodes=int(os.getenv("GRAPH_MAX_NODES", "1000")),
        graph_max_edges=int(os.getenv("GRAPH_MAX_EDGES", "2500")),
        quality_max_files=int(os.getenv("QUALITY_MAX_FILES", "100")),
        quality_ruff_timeout_seconds=float(os.getenv("QUALITY_RUFF_TIMEOUT_SECONDS", "30")),
        quality_cc_high_threshold=int(os.getenv("QUALITY_CC_HIGH_THRESHOLD", "21")),
        quality_cc_medium_threshold=int(os.getenv("QUALITY_CC_MEDIUM_THRESHOLD", "11")),
        quality_mi_high_threshold=float(os.getenv("QUALITY_MI_HIGH_THRESHOLD", "20")),
        quality_mi_medium_threshold=float(os.getenv("QUALITY_MI_MEDIUM_THRESHOLD", "50")),
    )
