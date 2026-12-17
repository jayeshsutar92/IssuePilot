import logging
import uuid
from typing import List
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session

from app.config import settings
from app.database import get_session
from app.models import Repository
from app.security import enforce_rate_limit, require_api_auth
from app.services.github import GitHubClient
from app.services.sync import sync_repository_issues

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/repos",
    tags=["Repositories"],
    dependencies=[Depends(require_api_auth)],
)


class ConnectRepoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    pat: str = Field(min_length=1, max_length=512)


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
    db: Session = Depends(get_session),
):
    await enforce_rate_limit(
        http_request,
        scope="repos_connect",
        resource_id=f"{request.owner}/{request.name}".lower(),
        max_requests=settings.RATE_LIMIT_CONNECT_MAX,
    )

    # 1. Verify credentials and get repo info from GitHub
    try:
        client = GitHubClient(pat=request.pat)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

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

    # 2. Check if already connected
    existing_repo = db.query(Repository).filter(Repository.github_id == github_id).first()
    if existing_repo:
        existing_repo.is_active = True
        db.add(existing_repo)
        db.commit()
        db.refresh(existing_repo)

        # Trigger background sync with primitive args so sync opens an isolated DB session
        background_tasks.add_task(
            sync_repository_issues,
            existing_repo.id,
            existing_repo.owner,
            existing_repo.name,
            request.pat,
        )
        return existing_repo

    # 3. Create repository record
    new_repo = Repository(
        owner=request.owner,
        name=request.name,
        github_id=github_id,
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
        request.pat,
    )

    return new_repo


@router.get("", response_model=List[RepoResponse])
async def list_repositories(db: Session = Depends(get_session)):
    return db.query(Repository).all()


@router.delete("/{repo_id}")
async def disconnect_repository(repo_id: uuid.UUID, db: Session = Depends(get_session)):
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    db.delete(repo)
    db.commit()
    return {"message": "Repository disconnected successfully"}
