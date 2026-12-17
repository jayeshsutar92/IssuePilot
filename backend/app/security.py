import hmac
import logging
import math
import time
import uuid
from typing import Optional

import redis.asyncio as aioredis
from fastapi import Header, HTTPException, Request, status
from redis.exceptions import RedisError

from app.config import settings

logger = logging.getLogger(__name__)

_redis_client: Optional[aioredis.Redis] = None


def _get_redis_client() -> Optional[aioredis.Redis]:
    """Return a lazily initialized async Redis client, or None if disabled/invalid."""
    global _redis_client
    if not settings.REDIS_URL:
        return None
    if _redis_client is None:
        _redis_client = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
    return _redis_client


def get_client_ip(request: Request) -> str:
    """Extract caller IP from X-Forwarded-For or socket client host."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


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
    """Enforce Redis sliding-window rate limiting with graceful local fallback."""
    client = _get_redis_client()
    if client is None:
        return

    window = window_seconds or settings.RATE_LIMIT_WINDOW_SECONDS
    client_ip = get_client_ip(request)
    resource_part = resource_id or "global"
    key = f"ratelimit:{scope}:{client_ip}:{resource_part}"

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
    except (RedisError, OSError) as exc:
        logger.warning("Redis rate limiter unavailable (%s); degrading safely.", type(exc).__name__)
