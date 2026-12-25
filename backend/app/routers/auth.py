import datetime
import hashlib
import hmac
import logging
import secrets
import uuid
from typing import Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from redis.exceptions import RedisError
from sqlmodel import Session

from app.config import settings
from app.database import get_session
from app.models import User
from app.security import (
    _get_redis_client,
    create_session_jwt,
    encrypt_token,
    enforce_rate_limit,
    verify_session_jwt,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

_SESSION_COOKIE_NAME = "issuepilot_session"
_STATE_COOKIE_NAME = "issuepilot_oauth_state"
_OAUTH_STATE_TTL_SECONDS = 300


class AuthUserResponse(BaseModel):
    id: uuid.UUID
    username: str
    avatar_url: Optional[str] = None


class LogoutResponse(BaseModel):
    message: str


def _is_cookie_secure() -> bool:
    return settings.ENVIRONMENT == "production"


def _sign_state_cookie(state: str) -> Optional[str]:
    """Create a signed fallback OAuth state token when Redis is unavailable."""
    secret = settings.SESSION_JWT_SECRET
    if not secret:
        return None
    sig = hmac.new(secret.encode("utf-8"), state.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{state}.{sig}"


def _verify_state_cookie(cookie_value: Optional[str], expected_state: str) -> bool:
    """Verify the fallback signed OAuth state cookie in constant time."""
    if not cookie_value or "." not in cookie_value or not settings.SESSION_JWT_SECRET:
        return False
    cookie_state, _, provided_sig = cookie_value.rpartition(".")
    if not hmac.compare_digest(cookie_state, expected_state):
        return False
    expected_sig = hmac.new(
        settings.SESSION_JWT_SECRET.encode("utf-8"),
        cookie_state.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(provided_sig, expected_sig)


async def _store_oauth_state(state: str) -> bool:
    """Store OAuth CSRF state in Redis with 5-minute TTL. Returns True if stored in Redis."""
    client = _get_redis_client()
    if client is None:
        return False
    try:
        await client.set(f"oauth_state:{state}", "1", ex=_OAUTH_STATE_TTL_SECONDS)
        return True
    except (RedisError, OSError) as exc:
        logger.warning("Redis unavailable for OAuth state storage (%s); using signed cookie fallback.", type(exc).__name__)
        return False


async def _consume_oauth_state(request: Request, state: Optional[str]) -> bool:
    """Validate and consume OAuth CSRF state from Redis or fallback signed HttpOnly cookie."""
    if not state or len(state) > 256:
        return False

    client = _get_redis_client()
    if client is not None:
        try:
            key = f"oauth_state:{state}"
            async with client.pipeline(transaction=True) as pipe:
                pipe.get(key)
                pipe.delete(key)
                results = await pipe.execute()
            if results[0] == "1":
                return True
        except (RedisError, OSError) as exc:
            logger.warning("Redis unavailable during OAuth state validation (%s).", type(exc).__name__)

    return _verify_state_cookie(request.cookies.get(_STATE_COOKIE_NAME), state)


@router.get("/github/login")
async def github_login(request: Request):
    """Initiate GitHub OAuth flow with CSRF state token."""
    await enforce_rate_limit(request, scope="auth_login", max_requests=30)

    if not settings.GITHUB_CLIENT_ID or not settings.GITHUB_OAUTH_REDIRECT_URI:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub OAuth is not configured.",
        )

    state = secrets.token_urlsafe(32)
    stored_in_redis = await _store_oauth_state(state)

    signed_cookie: Optional[str] = None
    if not stored_in_redis:
        signed_cookie = _sign_state_cookie(state)
        if not signed_cookie:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="OAuth state storage is not configured.",
            )

    query = urlencode(
        {
            "client_id": settings.GITHUB_CLIENT_ID,
            "redirect_uri": settings.GITHUB_OAUTH_REDIRECT_URI,
            "scope": "read:user repo",
            "state": state,
        }
    )
    redirect = RedirectResponse(
        url=f"https://github.com/login/oauth/authorize?{query}",
        status_code=status.HTTP_302_FOUND,
    )
    if signed_cookie:
        redirect.set_cookie(
            key=_STATE_COOKIE_NAME,
            value=signed_cookie,
            max_age=_OAUTH_STATE_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=_is_cookie_secure(),
            path="/",
        )
    return redirect


@router.get("/github/callback")
async def github_callback(
    request: Request,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    db: Session = Depends(get_session),
):
    """Handle GitHub OAuth callback, encrypt token, upsert user, and set session cookie."""
    await enforce_rate_limit(request, scope="auth_callback", max_requests=30)

    if error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GitHub OAuth authorization failed.",
        )

    if not await _consume_oauth_state(request, state):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired OAuth state.",
        )

    if not code or not code.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing GitHub authorization code.",
        )

    if (
        not settings.GITHUB_CLIENT_ID
        or not settings.GITHUB_CLIENT_SECRET
        or not settings.GITHUB_OAUTH_REDIRECT_URI
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub OAuth is not configured.",
        )

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            token_resp = await client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": settings.GITHUB_CLIENT_ID,
                    "client_secret": settings.GITHUB_CLIENT_SECRET,
                    "code": code.strip(),
                    "redirect_uri": settings.GITHUB_OAUTH_REDIRECT_URI,
                },
            )
        except httpx.HTTPError as exc:
            logger.warning("GitHub OAuth token request failed (%s).", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to authenticate with GitHub.",
            )

        if token_resp.status_code != 200:
            logger.warning("GitHub OAuth token exchange returned status %s.", token_resp.status_code)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to authenticate with GitHub.",
            )

        try:
            token_payload = token_resp.json()
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to authenticate with GitHub.",
            )

        access_token = token_payload.get("access_token") if isinstance(token_payload, dict) else None
        if not access_token or not isinstance(access_token, str):
            logger.warning("GitHub OAuth token response did not include an access token.")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to authenticate with GitHub.",
            )

        try:
            user_resp = await client.get(
                "https://api.github.com/user",
                headers={
                    "Accept": "application/vnd.github+json",
                    "Authorization": f"Bearer {access_token}",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
        except httpx.HTTPError as exc:
            logger.warning("GitHub user profile fetch failed (%s).", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to fetch GitHub profile.",
            )

        if user_resp.status_code != 200:
            logger.warning("GitHub user profile returned status %s.", user_resp.status_code)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to fetch GitHub profile.",
            )

        try:
            profile = user_resp.json()
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to fetch GitHub profile.",
            )

    github_id = profile.get("id") if isinstance(profile, dict) else None
    username = profile.get("login") if isinstance(profile, dict) else None
    avatar_url = profile.get("avatar_url") if isinstance(profile, dict) else None
    if not isinstance(github_id, int) or not isinstance(username, str) or not username:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid GitHub profile response.",
        )

    try:
        encrypted_token = encrypt_token(access_token)
        session_user = db.query(User).filter(User.github_id == github_id).first()
        now = datetime.datetime.utcnow()
        if session_user is None:
            session_user = User(
                github_id=github_id,
                username=username,
                avatar_url=avatar_url,
                encrypted_github_token=encrypted_token,
                created_at=now,
                updated_at=now,
            )
        else:
            session_user.username = username
            session_user.avatar_url = avatar_url
            session_user.encrypted_github_token = encrypted_token
            session_user.updated_at = now
        db.add(session_user)
        db.commit()
        db.refresh(session_user)
        session_jwt = create_session_jwt(session_user.id)
    except RuntimeError as exc:
        logger.error("OAuth security configuration error (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is not properly configured.",
        )

    frontend_base = settings.FRONTEND_URL or "http://localhost:3000"
    redirect = RedirectResponse(
        url=f"{frontend_base}/dashboard",
        status_code=status.HTTP_302_FOUND,
    )
    secure_cookie = _is_cookie_secure()
    redirect.set_cookie(
        key=_SESSION_COOKIE_NAME,
        value=session_jwt,
        max_age=settings.SESSION_JWT_EXPIRE_HOURS * 3600,
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
        path="/",
    )
    if _STATE_COOKIE_NAME in request.cookies:
        redirect.delete_cookie(
            key=_STATE_COOKIE_NAME,
            path="/",
            httponly=True,
            samesite="lax",
            secure=secure_cookie,
        )
    return redirect


@router.get("/me", response_model=AuthUserResponse)
async def get_current_user(
    request: Request,
    response: Response,
    db: Session = Depends(get_session),
):
    """Return safe profile details for the currently authenticated user."""
    response.headers["Cache-Control"] = "no-store"
    session_token = request.cookies.get(_SESSION_COOKIE_NAME)
    if not session_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = verify_session_jwt(session_token)
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return AuthUserResponse(
        id=user.id,
        username=user.username,
        avatar_url=user.avatar_url,
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(response: Response):
    """Clear the session cookie."""
    response.delete_cookie(
        key=_SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_is_cookie_secure(),
    )
    return LogoutResponse(message="Logged out successfully.")
