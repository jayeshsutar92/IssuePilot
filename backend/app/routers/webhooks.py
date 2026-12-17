import datetime
import hashlib
import hmac
import json

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from sqlmodel import Session

from app.config import settings
from app.database import get_session
from app.models import IssueTriage, Repository
from app.security import enforce_rate_limit
from app.services.triage import run_issue_triage

router = APIRouter(prefix="/api/webhooks", tags=["Webhooks"])


def _verify_github_signature(raw_body: bytes, signature_header: str | None, secret: str) -> bool:
    """Constant-time verification of GitHub's X-Hub-Signature-256 HMAC header."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    expected = f"sha256={digest}"
    return hmac.compare_digest(signature_header, expected)


@router.post("/github")
async def github_webhook_receiver(
    request: Request,
    background_tasks: BackgroundTasks,
    x_github_event: str = Header(None),
    x_hub_signature_256: str = Header(None),
    db: Session = Depends(get_session),
):
    """Receives signed webhook notifications from GitHub and triggers triage in background."""
    await enforce_rate_limit(
        request,
        scope="webhook_ip",
        max_requests=settings.RATE_LIMIT_WEBHOOK_MAX,
    )

    # Read raw request bytes BEFORE parsing JSON so HMAC verification uses exact wire bytes
    raw_body = await request.body()

    if not x_hub_signature_256 or not x_hub_signature_256.startswith("sha256="):
        raise HTTPException(status_code=401, detail="Missing or invalid webhook signature.")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    repo_data = payload.get("repository")
    github_repo_id = repo_data.get("id") if isinstance(repo_data, dict) else None

    repo = None
    if github_repo_id is not None:
        repo = db.query(Repository).filter(
            Repository.github_id == github_repo_id,
            Repository.is_active == True,
        ).first()

    # Require per-repo webhook_secret or configured GITHUB_WEBHOOK_SECRET; fail closed
    webhook_secret = (repo.webhook_secret if repo and repo.webhook_secret else settings.GITHUB_WEBHOOK_SECRET)
    if not webhook_secret:
        raise HTTPException(status_code=403, detail="Webhook signature verification is not configured.")

    if not _verify_github_signature(raw_body, x_hub_signature_256, webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid webhook signature.")

    if repo is not None:
        await enforce_rate_limit(
            request,
            scope="webhook_repo",
            resource_id=str(repo.id),
            max_requests=settings.RATE_LIMIT_WEBHOOK_MAX,
        )

    # We only process 'issues' events
    if x_github_event != "issues":
        return {"status": "ignored", "reason": f"Event type '{x_github_event}' is not triaged"}

    action = payload.get("action")
    # Triage issues when opened or edited
    if action not in ["opened", "edited"]:
        return {"status": "ignored", "reason": f"Action '{action}' is not triaged"}

    issue_data = payload.get("issue")
    if not isinstance(issue_data, dict) or not isinstance(repo_data, dict):
        raise HTTPException(status_code=400, detail="Missing issue or repository details in payload")

    if not repo:
        return {"status": "ignored", "reason": "Repository is not registered or active in IssuePilot"}

    issue_number = issue_data.get("number")
    title = issue_data.get("title")
    body = issue_data.get("body") or ""
    state = issue_data.get("state", "open")
    created_at_str = issue_data.get("created_at")

    try:
        github_created_at = datetime.datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))
    except Exception:
        github_created_at = datetime.datetime.utcnow()

    # Create or update database record
    db_issue = db.query(IssueTriage).filter(
        IssueTriage.repo_id == repo.id,
        IssueTriage.issue_number == issue_number,
    ).first()

    if not db_issue:
        db_issue = IssueTriage(
            repo_id=repo.id,
            issue_number=issue_number,
            title=title,
            body=body,
            state=state,
            github_created_at=github_created_at,
        )
    else:
        db_issue.title = title
        db_issue.body = body
        db_issue.state = state
        # Reset triage timestamp to trigger re-triage on edit
        db_issue.triaged_at = None

    db.add(db_issue)
    db.commit()
    db.refresh(db_issue)

    # Queue ADK Triage in background task
    background_tasks.add_task(
        run_issue_triage,
        repo.id,
        repo.owner,
        repo.name,
        issue_number,
        title,
        body,
    )

    return {"status": "queued", "issue_number": issue_number, "action": action}
