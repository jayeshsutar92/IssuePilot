import asyncio
import datetime
import hashlib
import hmac
import ipaddress
import logging
import math
import threading
import time
import uuid
from typing import Any, Optional

import jwt
import redis.asyncio as aioredis
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, Header, HTTPException, Request, status
from redis.exceptions import RedisError
from sqlmodel import Session

from app.config import settings
from app.database import get_session
from app.models import User

logger = logging.getLogger(__name__)

SESSION_COOKIE_NAME = "issuepilot_session"
_redis_client: Optional[aioredis.Redis] = None
_redis_loop: Optional[asyncio.AbstractEventLoop] = None
_memory_rate_limits: dict[str, list[float]] = {}
_memory_rate_limit_lock = threading.Lock()
_MEMORY_RATE_LIMIT_MAX_KEYS = 10_000
_warned_redis_rate_limit = False


def _get_fernet() -> Fernet:
    """Return a Fernet instance configured from TOKEN_ENCRYPTION_KEY, failing closed if missing/invalid."""
    raw_key = settings.TOKEN_ENCRYPTION_KEY
    if not raw_key:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY is not configured.")
    try:
        return Fernet(raw_key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY is not a valid Fernet key.") from exc


def encrypt_token(token: str) -> str:
    """Encrypt a GitHub OAuth access token using symmetric Fernet encryption."""
    if not token or not token.strip():
        raise ValueError("Token must not be empty.")
    return _get_fernet().encrypt(token.strip().encode("utf-8")).decode("utf-8")


def decrypt_token(cipher: str) -> str:
    """Decrypt a stored Fernet-encrypted GitHub OAuth access token."""
    if not cipher or not cipher.strip():
        raise RuntimeError("Encrypted token must not be empty.")
    try:
        return _get_fernet().decrypt(cipher.strip().encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise RuntimeError("Failed to decrypt stored GitHub token.") from exc


def create_session_jwt(user_id: uuid.UUID) -> str:
    """Sign an HS256 session JWT containing the authenticated user's UUID and unique jti."""
    secret = settings.SESSION_JWT_SECRET
    if not secret:
        raise RuntimeError("SESSION_JWT_SECRET is not configured.")
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {
        "sub": str(user_id),
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + datetime.timedelta(hours=settings.SESSION_JWT_EXPIRE_HOURS),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def _decode_session_payload(token: str) -> dict[str, Any]:
    """Decode and validate an HS256 session JWT payload."""
    secret = settings.SESSION_JWT_SECRET
    if not secret:
        logger.error("SESSION_JWT_SECRET is not configured; denying session verification.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Session authentication is not configured.",
        )
    if not token or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(
            token.strip(),
            secret,
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        uuid.UUID(str(payload["sub"]))
        return payload
    except (jwt.PyJWTError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def verify_session_jwt(token: str) -> uuid.UUID:
    """Verify an HS256 session JWT and return the authenticated user's UUID."""
    payload = _decode_session_payload(token)
    return uuid.UUID(str(payload["sub"]))


def _jwt_revocation_key(payload: dict[str, Any], raw_token: str) -> str:
    jti = payload.get("jti")
    if isinstance(jti, str) and jti.strip():
        return f"revoked_jwt:{jti.strip()}"
    digest = hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()
    return f"revoked_jwt:sha256:{digest}"


async def revoke_session_jwt(token: str) -> None:
    """Store a revoked JWT identifier in Redis until its remaining expiry."""
    if not token or not token.strip():
        return
    try:
        payload = _decode_session_payload(token)
    except HTTPException:
        return

    exp_raw = payload.get("exp")
    if not isinstance(exp_raw, (int, float)):
        return
    remaining_ttl = max(1, int(exp_raw - time.time()))
    client = _get_redis_client()
    if client is None:
        return

    try:
        await client.set(_jwt_revocation_key(payload, token), "1", ex=remaining_ttl)
    except (RedisError, OSError, RuntimeError) as exc:
        logger.warning(
            "Redis unavailable while revoking session JWT (%s); degrading safely.",
            type(exc).__name__,
        )


async def is_session_jwt_revoked(payload: dict[str, Any], raw_token: str) -> bool:
    """Check whether a verified session JWT has been revoked in Redis."""
    client = _get_redis_client()
    if client is None:
        return False
    try:
        val = await client.get(_jwt_revocation_key(payload, raw_token))
        return val == "1"
    except (RedisError, OSError, RuntimeError) as exc:
        logger.warning(
            "Redis unavailable while checking JWT revocation (%s); degrading safely.",
            type(exc).__name__,
        )
        return False


async def get_current_user(
    request: Request,
    db: Session = Depends(get_session),
) -> User:
    """Authenticate caller from the HttpOnly issuepilot_session cookie and return the User."""
    session_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not session_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = _decode_session_payload(session_token)
    if await is_session_jwt_revoked(payload, session_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = uuid.UUID(str(payload["sub"]))
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def _get_redis_client() -> Optional[aioredis.Redis]:
    """Return a lazily initialized async Redis client bound to the active event loop."""
    global _redis_client, _redis_loop
    if not settings.REDIS_URL:
        return None
    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None

    if _redis_client is None or _redis_loop is not current_loop:
        _redis_client = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        _redis_loop = current_loop
    return _redis_client


def _is_trusted_proxy_peer(peer_host: Optional[str]) -> bool:
    """Return True when peer_host is a private/loopback reverse proxy address."""
    if not peer_host:
        return False
    try:
        ip = ipaddress.ip_address(peer_host.strip())
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def get_client_ip(request: Request) -> str:
    """Resolve caller IP safely, ignoring spoofable leftmost X-Forwarded-For entries."""
    peer_host = request.client.host.strip() if request.client and request.client.host else ""

    if settings.TRUST_PROXY_HEADERS and (
        settings.IS_PRODUCTION or _is_trusted_proxy_peer(peer_host)
    ):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            valid_ips: list[str] = []
            for raw_entry in forwarded.split(","):
                candidate = raw_entry.strip()
                if not candidate:
                    continue
                try:
                    ipaddress.ip_address(candidate)
                    valid_ips.append(candidate)
                except ValueError:
                    continue
            if valid_ips:
                hop_index = max(0, len(valid_ips) - settings.TRUSTED_PROXY_HOPS)
                return valid_ips[hop_index]

    return peer_host or "unknown"


def _enforce_memory_rate_limit(key: str, max_requests: int, window: int) -> None:
    """Thread-safe bounded in-memory sliding-window limiter used when Redis is unavailable."""
    now = time.monotonic()
    window_start = now - window

    with _memory_rate_limit_lock:
        timestamps = [ts for ts in _memory_rate_limits.get(key, []) if ts > window_start]
        if len(timestamps) >= max_requests:
            _memory_rate_limits[key] = timestamps
            retry_after = max(1, math.ceil(timestamps[0] + window - now))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

        timestamps.append(now)
        _memory_rate_limits[key] = timestamps

        if len(_memory_rate_limits) > _MEMORY_RATE_LIMIT_MAX_KEYS:
            expired_keys = [
                k
                for k, v in _memory_rate_limits.items()
                if not v or v[-1] <= window_start
            ]
            for expired in expired_keys:
                _memory_rate_limits.pop(expired, None)
            while len(_memory_rate_limits) > _MEMORY_RATE_LIMIT_MAX_KEYS:
                oldest_key = next(iter(_memory_rate_limits))
                _memory_rate_limits.pop(oldest_key, None)


async def require_api_auth(
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
) -> None:
    """Fail-closed API key authentication via Authorization Bearer or X-API-Key."""
    expected_key = settings.API_ACCESS_KEY
    if not expected_key:
        logger.error("API_ACCESS_KEY is not configured; denying protected API request.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API authentication is not configured.",
        )

    provided_key: Optional[str] = None
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token.strip():
            provided_key = token.strip()
    elif x_api_key and x_api_key.strip():
        provided_key = x_api_key.strip()

    if not provided_key or not hmac.compare_digest(
        provided_key.encode("utf-8"), expected_key.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def enforce_rate_limit(
    request: Request,
    scope: str,
    max_requests: int,
    resource_id: Optional[str] = None,
    window_seconds: Optional[int] = None,
) -> None:
    """Enforce Redis sliding-window rate limiting with bounded in-memory fallback."""
    global _warned_redis_rate_limit
    window = window_seconds or settings.RATE_LIMIT_WINDOW_SECONDS
    client_ip = get_client_ip(request)
    resource_part = resource_id or "global"
    key = f"ratelimit:{scope}:{client_ip}:{resource_part}"

    client = _get_redis_client()
    if client is None:
        if not _warned_redis_rate_limit:
            logger.warning("Redis rate limiter not configured; using in-memory fallback.")
            _warned_redis_rate_limit = True
        _enforce_memory_rate_limit(key, max_requests, window)
        return

    now = time.time()
    window_start = now - window
    member = f"{now}:{uuid.uuid4().hex}"

    try:
        async with client.pipeline(transaction=True) as pipe:
            pipe.zremrangebyscore(key, 0, window_start)
            pipe.zcard(key)
            pipe.zadd(key, {member: now})
            pipe.expire(key, window + 1)
            results = await pipe.execute()

        current_count = int(results[1])
        if current_count >= max_requests:
            # Remove the speculative entry we just added so blocked retries don't extend lockout
            await client.zrem(key, member)
            oldest = await client.zrange(key, 0, 0, withscores=True)
            retry_after = (
                max(1, math.ceil(oldest[0][1] + window - now)) if oldest else window
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )
    except HTTPException:
        raise
    except (RedisError, OSError, RuntimeError) as exc:
        if not _warned_redis_rate_limit:
            logger.warning(
                "Redis rate limiter unavailable (%s); using in-memory fallback.",
                type(exc).__name__,
            )
            _warned_redis_rate_limit = True
        _enforce_memory_rate_limit(key, max_requests, window)
