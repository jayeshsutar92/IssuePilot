import logging
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from dotenv import load_dotenv

# Load env variables from backend/.env and root .env if present (process env takes precedence)
_BACKEND_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
_ROOT_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(_BACKEND_ENV_PATH)
load_dotenv(_ROOT_ENV_PATH)

logger = logging.getLogger(__name__)


def _parse_allowed_origins(raw: str) -> list[str]:
    """Parse comma-separated CORS origins, rejecting wildcards for credentialed requests."""
    origins: list[str] = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if origin and origin != "*":
            origins.append(origin)
    return origins


def _resolve_container_db_host(db_url: str) -> str:
    """When running inside Docker with a localhost DATABASE_URL, route to host.docker.internal."""
    if not db_url:
        return db_url
    in_docker = (
        os.getenv("RUNNING_IN_DOCKER", "").lower() in {"1", "true"}
        or Path("/.dockerenv").exists()
    )
    if not in_docker:
        return db_url
    parsed = urlparse(db_url)
    if parsed.hostname in {"localhost", "127.0.0.1"}:
        userinfo, sep, _ = parsed.netloc.rpartition("@")
        userinfo_prefix = f"{userinfo}@" if sep else ""
        port_part = f":{parsed.port}" if parsed.port else ""
        return parsed._replace(
            netloc=f"{userinfo_prefix}host.docker.internal{port_part}"
        ).geturl()
    return db_url


def validate_database_url(db_url: str, is_production: bool) -> None:
    """Fail fast when DATABASE_URL is missing/empty, and reject placeholder credentials in production."""
    if not db_url:
        raise RuntimeError(
            "DATABASE_URL is not set. Configure DATABASE_URL in backend/.env, root .env, "
            "or process environment variables."
        )
    if not is_production:
        return
    parsed = urlparse(db_url)
    placeholder_passwords = {
        "",
        "password",
        "your_password",
        "changeme",
        "your_secure_postgres_password_here",
    }
    if parsed.password is None or parsed.password in placeholder_passwords:
        raise RuntimeError(
            "DATABASE_URL must configure non-default database credentials in production mode."
        )


def _parse_cookie_samesite(raw: str) -> Literal["lax", "strict", "none"]:
    cleaned = raw.strip().lower()
    if cleaned in {"lax", "strict", "none"}:
        return cleaned  # type: ignore[return-value]
    return "lax"


def validate_oauth_settings(
    is_production: bool,
    github_client_id: str,
    github_client_secret: str,
    github_oauth_redirect_uri: str,
    frontend_url: str,
    session_jwt_secret: str,
    token_encryption_key: str,
) -> None:
    """Fail fast in production when required GitHub OAuth / crypto env vars are missing."""
    if not is_production:
        return
    required = {
        "GITHUB_CLIENT_ID": github_client_id,
        "GITHUB_CLIENT_SECRET": github_client_secret,
        "GITHUB_OAUTH_REDIRECT_URI": github_oauth_redirect_uri,
        "FRONTEND_URL": frontend_url,
        "SESSION_JWT_SECRET": session_jwt_secret,
        "TOKEN_ENCRYPTION_KEY": token_encryption_key,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError(
            f"Missing required OAuth configuration in production mode: {', '.join(missing)}"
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
    DATABASE_URL: str = _resolve_container_db_host(os.getenv("DATABASE_URL", "").strip())
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    GITHUB_PAT: str = os.getenv("GITHUB_PAT", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
    GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY", "").strip()
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "").strip()
    GROQ_MODEL: str = (
        os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"
    )
    API_ACCESS_KEY: str = os.getenv("API_ACCESS_KEY", "").strip()
    GITHUB_WEBHOOK_SECRET: str = os.getenv("GITHUB_WEBHOOK_SECRET", "").strip()
    GITHUB_CLIENT_ID: str = os.getenv("GITHUB_CLIENT_ID", "").strip()
    GITHUB_CLIENT_SECRET: str = os.getenv("GITHUB_CLIENT_SECRET", "").strip()
    GITHUB_OAUTH_REDIRECT_URI: str = os.getenv("GITHUB_OAUTH_REDIRECT_URI", "").strip()
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
    SESSION_JWT_SECRET: str = os.getenv("SESSION_JWT_SECRET", "").strip()
    SESSION_JWT_EXPIRE_HOURS: int = int(os.getenv("SESSION_JWT_EXPIRE_HOURS", "168"))
    TOKEN_ENCRYPTION_KEY: str = os.getenv("TOKEN_ENCRYPTION_KEY", "").strip()
    ALLOWED_ORIGINS: list[str] = _parse_allowed_origins(
        os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,https://issue-pilot-psi.vercel.app")
    )
    MAX_REQUEST_BODY_BYTES: int = int(os.getenv("MAX_REQUEST_BODY_BYTES", str(1024 * 1024)))
    RATE_LIMIT_WINDOW_SECONDS: int = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
    RATE_LIMIT_CONNECT_MAX: int = int(os.getenv("RATE_LIMIT_CONNECT_MAX", "10"))
    RATE_LIMIT_WEBHOOK_MAX: int = int(os.getenv("RATE_LIMIT_WEBHOOK_MAX", "60"))
    RATE_LIMIT_TRIAGE_MAX: int = int(os.getenv("RATE_LIMIT_TRIAGE_MAX", "20"))
    RATE_LIMIT_GFI_SCAN_MAX: int = int(os.getenv("RATE_LIMIT_GFI_SCAN_MAX", "10"))
    TRUST_PROXY_HEADERS: bool = (
        os.getenv("TRUST_PROXY_HEADERS", "true" if IS_PRODUCTION else "false")
        .strip()
        .lower()
        in {"1", "true", "yes", "on"}
    )
    TRUSTED_PROXY_HOPS: int = max(1, int(os.getenv("TRUSTED_PROXY_HOPS", "1")))
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = _parse_cookie_samesite(
        os.getenv("COOKIE_SAMESITE", "lax")
    )

    def __init__(self) -> None:
        validate_database_url(self.DATABASE_URL, self.IS_PRODUCTION)
        validate_oauth_settings(
            is_production=self.IS_PRODUCTION,
            github_client_id=self.GITHUB_CLIENT_ID,
            github_client_secret=self.GITHUB_CLIENT_SECRET,
            github_oauth_redirect_uri=self.GITHUB_OAUTH_REDIRECT_URI,
            frontend_url=self.FRONTEND_URL,
            session_jwt_secret=self.SESSION_JWT_SECRET,
            token_encryption_key=self.TOKEN_ENCRYPTION_KEY,
        )


settings = Settings()
