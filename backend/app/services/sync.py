import datetime
import logging
import uuid

from sqlmodel import Session

from app.database import engine
from app.models import IssueTriage
from app.services.github import GitHubClient
from app.services.triage import run_issue_triage

logger = logging.getLogger(__name__)


async def sync_repository_issues(repo_id: uuid.UUID, owner: str, name: str, pat: str) -> None:
    """Syncs issues for a repository from GitHub using an isolated DB session and triages them."""
    client = GitHubClient(pat=pat)
    try:
        # 1. Fetch issues from GitHub API
        github_issues = await client.get_repository_issues(owner=owner, repo=name)

        issues_to_triage: list[tuple[int, str, str]] = []
        with Session(engine) as db_session:
            for gh_issue in github_issues:
                issue_number = gh_issue.get("number")
                title = gh_issue.get("title") or "Untitled"
                body = gh_issue.get("body") or ""
                state = gh_issue.get("state", "open")
                github_created_at_str = gh_issue.get("created_at")

                # Parse datetime
                try:
                    github_created_at = datetime.datetime.fromisoformat(
                        github_created_at_str.replace("Z", "+00:00")
                    )
                except Exception:
                    github_created_at = datetime.datetime.utcnow()

                # Check if issue already exists in db
                db_issue = (
                    db_session.query(IssueTriage)
                    .filter(
                        IssueTriage.repo_id == repo_id,
                        IssueTriage.issue_number == issue_number,
                    )
                    .first()
                )

                if not db_issue:
                    db_issue = IssueTriage(
                        repo_id=repo_id,
                        issue_number=issue_number,
                        title=title,
                        body=body,
                        state=state,
                        github_created_at=github_created_at,
                    )
                    db_session.add(db_issue)
                    db_session.commit()
                    db_session.refresh(db_issue)

                if not db_issue.triaged_at:
                    issues_to_triage.append((issue_number, title, body))

        # Trigger triage sequentially outside the sync session (each triage opens its own session)
        for issue_number, title, body in issues_to_triage:
            try:
                await run_issue_triage(
                    repo_id=repo_id,
                    owner=owner,
                    repo=name,
                    issue_number=issue_number,
                    title=title,
                    body=body,
                )
            except Exception as triage_err:
                logger.error(
                    "Error triaging issue %s/%s#%s (%s)",
                    owner,
                    name,
                    issue_number,
                    type(triage_err).__name__,
                )

    except Exception as e:
        logger.error("Error syncing repository %s/%s (%s)", owner, name, type(e).__name__)
    finally:
        await client.close()
