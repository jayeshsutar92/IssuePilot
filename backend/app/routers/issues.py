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
from app.models import IssueTriage, Repository
from app.security import enforce_rate_limit, require_api_auth
from app.services.triage import get_triage_status, run_issue_triage, set_triage_status

router = APIRouter(
    prefix="/api/issues",
    tags=["Issues"],
    dependencies=[Depends(require_api_auth)],
)


class ManualTriageResponse(BaseModel):
    message: str
    triage_status: str
    issue: IssueTriage


class TriageStatusResponse(BaseModel):
    issue_id: uuid.UUID
    status: str
    reason: Optional[str] = None


@router.get("", response_model=List[IssueTriage])
async def list_issues(
    repo_id: Optional[uuid.UUID] = None,
    priority: Optional[PriorityEnum] = None,
    is_duplicate: Optional[bool] = None,
    db: Session = Depends(get_session),
):
    query = db.query(IssueTriage)
    if repo_id:
        repo = db.query(Repository).filter(Repository.id == repo_id).first()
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
    response: Response,
    db: Session = Depends(get_session),
):
    response.headers["Cache-Control"] = "no-store"
    issue = db.query(IssueTriage).filter(IssueTriage.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")
    return issue


@router.get("/{issue_id}/status", response_model=TriageStatusResponse)
async def get_issue_triage_status(
    issue_id: uuid.UUID,
    response: Response,
    db: Session = Depends(get_session),
):
    response.headers["Cache-Control"] = "no-store"
    issue = db.query(IssueTriage).filter(IssueTriage.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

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
    db: Session = Depends(get_session),
):
    await enforce_rate_limit(
        request,
        scope="issue_triage",
        resource_id=str(issue_id),
        max_requests=settings.RATE_LIMIT_TRIAGE_MAX,
    )

    issue = db.query(IssueTriage).filter(IssueTriage.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="Issue not found")

    repo = db.query(Repository).filter(Repository.id == issue.repo_id).first()
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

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
