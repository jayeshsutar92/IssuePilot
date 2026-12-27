import uuid
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlmodel import Session

from app.agent.schemas import PriorityEnum
from app.config import settings
from app.database import get_session
from app.models import IssueTriage, Repository, User
from app.security import enforce_rate_limit, get_current_user
from app.services.triage import get_triage_status, run_issue_triage, set_triage_status

router = APIRouter(prefix="/api/issues", tags=["Issues"])


class ManualTriageResponse(BaseModel):
    message: str
    triage_status: str
    issue: IssueTriage


class TriageStatusResponse(BaseModel):
    issue_id: uuid.UUID
    status: str
    reason: Optional[str] = None


def _get_owned_issue(
    db: Session, issue_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[IssueTriage, Repository]:
    """Fetch an issue only if its parent repository belongs to user_id."""
    row = (
        db.query(IssueTriage, Repository)
        .join(Repository, IssueTriage.repo_id == Repository.id)
        .filter(
            IssueTriage.id == issue_id,
            Repository.owner_user_id == user_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Issue not found")
    return row


@router.get("", response_model=List[IssueTriage])
async def list_issues(
    request: Request,
    repo_id: Optional[uuid.UUID] = None,
    priority: Optional[PriorityEnum] = None,
    is_duplicate: Optional[bool] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    await enforce_rate_limit(
        request,
        scope="issues_list",
        resource_id=str(current_user.id),
        max_requests=60,
    )
    query = (
        db.query(IssueTriage)
        .join(Repository, IssueTriage.repo_id == Repository.id)
        .filter(Repository.owner_user_id == current_user.id)
    )
    if repo_id:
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
        query = query.filter(IssueTriage.repo_id == repo_id)
    if priority:
        query = query.filter(IssueTriage.priority == priority.value)
    if is_duplicate is not None:
        query = query.filter(IssueTriage.is_duplicate == is_duplicate)

    # Sort issues (triaged first, or github created date)
    issues = query.order_by(IssueTriage.github_created_at.desc()).all()
    return JSONResponse(
        content=jsonable_encoder([issue.dict() for issue in issues]),
        headers={"Cache-Control": "no-store"},
    )


@router.get("/{issue_id}", response_model=IssueTriage)
async def get_issue_details(
    issue_id: uuid.UUID,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    await enforce_rate_limit(
        request,
        scope="issue_read",
        resource_id=f"{current_user.id}:{issue_id}",
        max_requests=120,
    )
    response.headers["Cache-Control"] = "no-store"
    issue, _ = _get_owned_issue(db, issue_id, current_user.id)
    return issue


@router.get("/{issue_id}/status", response_model=TriageStatusResponse)
async def get_issue_triage_status(
    issue_id: uuid.UUID,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    await enforce_rate_limit(
        request,
        scope="issue_read",
        resource_id=f"{current_user.id}:{issue_id}",
        max_requests=120,
    )
    response.headers["Cache-Control"] = "no-store"
    issue, _ = _get_owned_issue(db, issue_id, current_user.id)

    tracked = await get_triage_status(issue_id)
    if tracked:
        return TriageStatusResponse(
            issue_id=issue_id,
            status=tracked.get("status") or "unknown",
            reason=tracked.get("reason"),
        )
    return TriageStatusResponse(
        issue_id=issue_id,
        status="succeeded" if issue.triaged_at else "pending",
    )


@router.post("/{issue_id}/triage", response_model=ManualTriageResponse)
async def trigger_manual_triage(
    issue_id: uuid.UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    await enforce_rate_limit(
        request,
        scope="issue_triage",
        resource_id=f"{current_user.id}:{issue_id}",
        max_requests=settings.RATE_LIMIT_TRIAGE_MAX,
    )

    issue, repo = _get_owned_issue(db, issue_id, current_user.id)

    # Preserve existing valid triage data until replacement triage succeeds
    await set_triage_status(issue.id, "queued")

    # Run triage in background task
    background_tasks.add_task(
        run_issue_triage,
        repo.id,
        repo.owner,
        repo.name,
        issue.issue_number,
        issue.title,
        issue.body,
    )

    return ManualTriageResponse(
        message="Triage triggered in background",
        triage_status="queued",
        issue=issue,
    )
