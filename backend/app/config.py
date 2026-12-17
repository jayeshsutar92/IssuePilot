import logging
import os
from urllib.parse import urlparse

from dotenv import load_dotenv

# Load env variables from .env if present
load_dotenv()

logger = logging.getLogger(__name__)


def _parse_allowed_origins(raw: str) -> list[str]:
    """Parse comma-separated CORS origins, rejecting wildcards for credentialed requests."""
    origins: list[str] = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if origin and origin != "*":
            origins.append(origin)
    return origins


def validate_production_database_url(db_url: str, is_production: bool) -> None:
    """Fail fast in production when DATABASE_URL is missing or uses default placeholder credentials."""
    if not is_production:
        return
    if not db_url:
        raise RuntimeError("DATABASE_URL must be configured in production mode.")
    parsed = urlparse(db_url)
    placeholder_passwords = {"", "password", "your_password", "changeme"}
    if parsed.password is None or parsed.password in placeholder_passwords:
        raise RuntimeError(
            "DATABASE_URL must configure non-default database credentials in production mode."
        )


def resolve_ai_provider_mode(
    gemini_api_key: str, google_api_key: str
) -> tuple[str, str]:
    """Resolve AI Studio key precedence without logging any secret values."""
    if gemini_api_key:
        if google_api_key and google_api_key != gemini_api_key:
            logger.warning(
                "Both GEMINI_API_KEY and GOOGLE_API_KEY are set; using GEMINI_API_KEY."
            )
        return ("GEMINI_API_KEY", gemini_api_key)
    if google_api_key:
        return ("GOOGLE_API_KEY", google_api_key)
    return ("NONE", "")


class Settings:
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development").strip().lower()
    IS_PRODUCTION: bool = ENVIRONMENT in {"prod", "production"} or bool(os.getenv("RENDER"))
    SQL_ECHO: bool = os.getenv("SQL_ECHO", "false").strip().lower() in {"1", "true", "yes", "on"}
    DATABASE_URL: str = (
        os.getenv("DATABASE_URL", "").strip()
        if IS_PRODUCTION
        else os.getenv("DATABASE_URL", "postgresql://localhost:5432/issuepilot").strip()
    )
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    GITHUB_PAT: str = os.getenv("GITHUB_PAT", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
    GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY", "").strip()
    API_ACCESS_KEY: str = os.getenv("API_ACCESS_KEY", "").strip()
    GITHUB_WEBHOOK_SECRET: str = os.getenv("GITHUB_WEBHOOK_SECRET", "").strip()
    ALLOWED_ORIGINS: list[str] = _parse_allowed_origins(
        os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,https://issue-pilot-psi.vercel.app")
    )
    MAX_REQUEST_BODY_BYTES: int = int(os.getenv("MAX_REQUEST_BODY_BYTES", str(1024 * 1024)))
    RATE_LIMIT_WINDOW_SECONDS: int = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
    RATE_LIMIT_CONNECT_MAX: int = int(os.getenv("RATE_LIMIT_CONNECT_MAX", "10"))
    RATE_LIMIT_WEBHOOK_MAX: int = int(os.getenv("RATE_LIMIT_WEBHOOK_MAX", "60"))
    RATE_LIMIT_TRIAGE_MAX: int = int(os.getenv("RATE_LIMIT_TRIAGE_MAX", "20"))


settings = Settings()
