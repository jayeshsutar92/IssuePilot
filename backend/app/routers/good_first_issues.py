import logging
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app.config import settings
from app.models import User
from app.schemas.good_first_issue import GoodFirstIssueItem, GoodFirstIssueScanRequest
from app.security import decrypt_token, enforce_rate_limit, get_current_user
from app.services.github import GitHubClient
from app.services.good_first_issue import (
    GoodFirstIssueScanError,
    find_good_first_issues,
    get_cached_good_first_issues,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/good-first-issues", tags=["Good First Issues"])


class CuratedRepoItem(BaseModel):
    owner: str
    name: str
    description: str
    language: str


_CURATED_REPOS: list[CuratedRepoItem] = [
    CuratedRepoItem(
        owner="tiangolo",
        name="fastapi",
        description="Modern, fast Python web framework for building APIs with standard type hints.",
        language="Python",
    ),
    CuratedRepoItem(
        owner="pallets",
        name="flask",
        description="Lightweight WSGI web application framework in Python with thorough docs and tests.",
        language="Python",
    ),
    CuratedRepoItem(
        owner="pytest-dev",
        name="pytest",
        description="Mature full-featured Python testing framework with clear contributor guides.",
        language="Python",
    ),
    CuratedRepoItem(
        owner="vercel",
        name="next.js",
        description="The React Framework for the Web, with active docs and small bug issues.",
        language="TypeScript",
    ),
    CuratedRepoItem(
        owner="shadcn-ui",
        name="ui",
        description="Accessible UI component library built with Radix UI and Tailwind CSS.",
        language="TypeScript",
    ),
]


async def _verify_repo_access_and_scope(
    owner: str, name: str, github_token: str, user_id: object
) -> str | None:
    """Verify repository exists/is accessible to caller and isolate Redis cache for private repos."""
    try:
        client = GitHubClient(pat=github_token)
    except ValueError as exc:
        logger.warning("Invalid GitHub token for repository lookup (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=400,
            detail="Invalid repository or authentication configuration.",
        ) from exc

    try:
        safe_owner = quote(owner, safe="")
        safe_name = quote(name, safe="")
        response = await client.client.get(
            f"https://api.github.com/repos/{safe_owner}/{safe_name}"
        )
        if response.status_code == 404:
            raise HTTPException(
                status_code=404,
                detail="Repository not found or inaccessible on GitHub.",
            )
        if response.status_code != 200:
            logger.warning(
                "GitHub repository lookup failed for %s/%s (status=%s).",
                owner,
                name,
                response.status_code,
            )
            raise HTTPException(
                status_code=400,
                detail="Failed to verify repository on GitHub.",
            )
        repo_meta = response.json()
        if bool(repo_meta.get("private")):
            return f"user:{user_id}"
        return None
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning(
            "Unexpected error verifying repository %s/%s on GitHub (%s).",
            owner,
            name,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=502,
            detail="Failed to verify repository on GitHub.",
        ) from exc
    finally:
        await client.close()


@router.get("/curated", response_model=list[CuratedRepoItem])
async def get_curated_good_first_issue_repos(request: Request) -> list[CuratedRepoItem]:
    """Return static curated open-source starter repositories for immediate exploration."""
    await enforce_rate_limit(request, scope="gfi_curated", max_requests=60)
    return _CURATED_REPOS


@router.post("/scan", response_model=list[GoodFirstIssueItem])
async def scan_good_first_issues(
    request: GoodFirstIssueScanRequest,
    http_request: Request,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[GoodFirstIssueItem]:
    """Scan a GitHub repository for beginner-friendly issues using caller OAuth token & Groq."""
    response.headers["Cache-Control"] = "no-store"

    await enforce_rate_limit(
        http_request,
        scope="gfi_scan",
        resource_id=f"{current_user.id}:{request.owner}/{request.name}".lower(),
        max_requests=settings.RATE_LIMIT_GFI_SCAN_MAX,
    )

    cached = await get_cached_good_first_issues(
        request.owner,
        request.name,
        max_issues=request.max_issues,
        user_scope=f"user:{current_user.id}",
    )
    if cached is not None:
        return cached

    try:
        decrypted_token = decrypt_token(current_user.encrypted_github_token)
    except RuntimeError as exc:
        logger.error("Failed to decrypt GitHub OAuth token for user %s", current_user.id)
        raise HTTPException(
            status_code=502,
            detail="Stored GitHub authentication is invalid. Please sign in again.",
        ) from exc

    cache_scope = await _verify_repo_access_and_scope(
        request.owner,
        request.name,
        decrypted_token,
        current_user.id,
    )

    try:
        return await find_good_first_issues(
            request.owner,
            request.name,
            github_token=decrypted_token,
            max_issues=request.max_issues,
            cache_scope=cache_scope,
        )
    except ValueError as exc:
        logger.warning("Invalid GFI scan parameters (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=400,
            detail="Invalid repository scan parameters.",
        ) from exc
    except GoodFirstIssueScanError as exc:
        raise HTTPException(
            status_code=502,
            detail="Failed to fetch open issues from GitHub.",
        ) from exc
