import datetime
import logging
import uuid

from sqlmodel import Session

from app.database import engine
from app.models import IssueTriage, User
from app.security import decrypt_token
from app.services.github import GitHubClient
from app.services.triage import run_issue_triage

logger = logging.getLogger(__name__)
_MAX_TRIAGE_ISSUES_PER_SYNC = 15


async def sync_repository_issues(
    repo_id: uuid.UUID,
    owner: str,
    name: str,
    owner_user_id: uuid.UUID,
) -> None:
    """Syncs issues for a repository using the owner's decrypted OAuth token and an isolated DB session."""
    client: GitHubClient | None = None
    issues_to_triage: list[tuple[int, str, str]] = []

    try:
        with Session(engine) as db_session:
            user = db_session.query(User).filter(User.id == owner_user_id).first()
            if not user:
                logger.error(
                    "Cannot sync %s/%s: repository owner %s not found.",
                    owner,
                    name,
                    owner_user_id,
                )
                return

            try:
                access_token = decrypt_token(user.encrypted_github_token)
            except RuntimeError:
                logger.error(
                    "Cannot sync %s/%s: failed to decrypt owner GitHub token.",
                    owner,
                    name,
                )
                return

            client = GitHubClient(pat=access_token)
            github_issues = await client.get_repository_issues(owner=owner, repo=name)

            for gh_issue in github_issues:
                issue_number = gh_issue.get("number")
                title = gh_issue.get("title") or "Untitled"
                body = gh_issue.get("body") or ""
                state = gh_issue.get("state", "open")
                github_created_at_str = gh_issue.get("created_at")

                try:
                    github_created_at = datetime.datetime.fromisoformat(
                        github_created_at_str.replace("Z", "+00:00")
                    )
                except Exception:
                    github_created_at = datetime.datetime.utcnow()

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

        # Trigger triage outside the sync session, capped to prevent Groq quota bursts on large repos
        if len(issues_to_triage) > _MAX_TRIAGE_ISSUES_PER_SYNC:
            logger.info(
                "Capping initial sync triage for %s/%s from %s to %s most recent issues.",
                owner,
                name,
                len(issues_to_triage),
                _MAX_TRIAGE_ISSUES_PER_SYNC,
            )
        for issue_number, title, body in issues_to_triage[:_MAX_TRIAGE_ISSUES_PER_SYNC]:
            try:
                await run_issue_triage(
                    repo_id=repo_id,
                    owner=owner,
                    repo=name,
                    issue_number=issue_number,
                    title=title,
                    body=body,
                    github_token=access_token,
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
        if client is not None:
            await client.close()
