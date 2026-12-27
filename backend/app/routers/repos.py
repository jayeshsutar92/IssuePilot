import logging
import secrets
import uuid
from typing import List
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlmodel import Session

from app.config import settings
from app.database import get_session
from app.models import Repository, User
from app.security import decrypt_token, enforce_rate_limit, get_current_user
from app.services.github import GitHubClient
from app.services.sync import sync_repository_issues

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/repos", tags=["Repositories"])


class ConnectRepoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")

    @field_validator("owner", "name", mode="before")
    @classmethod
    def _strip_segment(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("owner", "name")
    @classmethod
    def _reject_dot_segments(cls, value: str) -> str:
        if value in {".", ".."}:
            raise ValueError("Invalid repository identifier segment.")
        return value


class RepoResponse(BaseModel):
    id: uuid.UUID
    owner: str
    name: str
    github_id: int
    is_active: bool


@router.post("/connect", response_model=RepoResponse)
async def connect_repository(
    request: ConnectRepoRequest,
    http_request: Request,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    await enforce_rate_limit(
        http_request,
        scope="repos_connect",
        resource_id=f"{current_user.id}:{request.owner}/{request.name}".lower(),
        max_requests=settings.RATE_LIMIT_CONNECT_MAX,
    )

    try:
        decrypted_token = decrypt_token(current_user.encrypted_github_token)
    except RuntimeError:
        logger.error("Failed to decrypt GitHub OAuth token for user %s", current_user.id)
        raise HTTPException(
            status_code=502,
            detail="Stored GitHub authentication is invalid. Please sign in again.",
        )

    # 1. Verify repository access using the authenticated user's OAuth token
    try:
        client = GitHubClient(pat=decrypted_token)
    except ValueError as exc:
        logger.warning("Invalid GitHub token during repo connect (%s).", type(exc).__name__)
        raise HTTPException(
            status_code=400,
            detail="Invalid repository or authentication configuration.",
        ) from exc

    try:
        safe_owner = quote(request.owner, safe="")
        safe_name = quote(request.name, safe="")
        response = await client.client.get(
            f"https://api.github.com/repos/{safe_owner}/{safe_name}"
        )
        if response.status_code != 200:
            logger.warning(
                "GitHub repository verification failed with status %s",
                response.status_code,
            )
            raise HTTPException(
                status_code=400,
                detail="Failed to verify repository on GitHub.",
            )
        repo_data = response.json()
        github_id = repo_data.get("id")
        if not github_id:
            raise HTTPException(
                status_code=400,
                detail="Failed to verify repository on GitHub.",
            )
    except HTTPException:
        raise
    except Exception:
        logger.exception("Unexpected error while verifying repository on GitHub")
        raise HTTPException(
            status_code=502,
            detail="Failed to verify repository on GitHub.",
        )
    finally:
        await client.close()

    # 2. Check if already connected (prevent cross-user hijacking)
    existing_repo = db.query(Repository).filter(Repository.github_id == github_id).first()
    if existing_repo:
        if existing_repo.owner_user_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="Repository is already connected to another account.",
            )
        if not existing_repo.webhook_secret:
            existing_repo.webhook_secret = secrets.token_hex(32)
        existing_repo.is_active = True
        db.add(existing_repo)
        db.commit()
        db.refresh(existing_repo)

        background_tasks.add_task(
            sync_repository_issues,
            existing_repo.id,
            existing_repo.owner,
            existing_repo.name,
            current_user.id,
        )
        return existing_repo

    # 3. Create repository record owned by current_user with per-repo webhook secret
    new_repo = Repository(
        owner_user_id=current_user.id,
        owner=request.owner,
        name=request.name,
        github_id=github_id,
        webhook_secret=secrets.token_hex(32),
        is_active=True,
    )
    db.add(new_repo)
    db.commit()
    db.refresh(new_repo)

    # 4. Trigger initial background synchronization with isolated DB session
    background_tasks.add_task(
        sync_repository_issues,
        new_repo.id,
        new_repo.owner,
        new_repo.name,
        current_user.id,
    )

    return new_repo


@router.get("", response_model=List[RepoResponse])
async def list_repositories(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    await enforce_rate_limit(
        request,
        scope="repos_list",
        resource_id=str(current_user.id),
        max_requests=60,
    )
    return (
        db.query(Repository)
        .filter(Repository.owner_user_id == current_user.id)
        .all()
    )


@router.delete("/{repo_id}")
async def disconnect_repository(
    repo_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    repo = (
        db.query(Repository)
        .filter(
            Repository.id == repo_id,
            Repository.owner_user_id == current_user.id,
        )
        .first()
    )
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    db.delete(repo)
    db.commit()
    return {"message": "Repository disconnected successfully"}
