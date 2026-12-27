import datetime
import json
import logging
import uuid

from redis.exceptions import RedisError
from sqlmodel import Session

from app.agent.agent import run_triage_workflow
from app.agent.groq_client import GroqClientError
from app.database import engine
from app.models import IssueTriage, Repository, User
from app.security import _get_redis_client, decrypt_token

logger = logging.getLogger(__name__)

_TRIAGE_STATUS_TTL_SECONDS = 3600
_triage_status_fallback: dict[str, dict[str, str | None]] = {}


def _classify_triage_error(exc: Exception) -> str:
    """Map internal AI/runtime exceptions to sanitized client-safe failure reasons."""
    msg = str(exc).lower()
    if "429" in msg or "rate-limit" in msg or "rate limit" in msg or "quota" in msg or "resource_exhausted" in msg:
        return "AI provider rate limit or quota exceeded."
    if "timeout" in msg or "timed out" in msg:
        return "AI provider request timed out."
    if "groq_api_key" in msg or "api key" in msg or "401" in msg or "403" in msg or "authentication" in msg:
        return "AI provider authentication failed."
    return "Triage execution failed."


def _resolve_repo_owner_token(
    db_session: Session, repo_id: uuid.UUID | str
) -> str | None:
    """Load and decrypt the repository owner's GitHub OAuth token when available."""
    try:
        parsed_repo_id = repo_id if isinstance(repo_id, uuid.UUID) else uuid.UUID(str(repo_id))
    except (ValueError, TypeError):
        return None

    row = (
        db_session.query(User)
        .join(Repository, Repository.owner_user_id == User.id)
        .filter(Repository.id == parsed_repo_id)
        .first()
    )
    if not row or not row.encrypted_github_token:
        return None

    try:
        return decrypt_token(row.encrypted_github_token)
    except RuntimeError:
        logger.warning(
            "Failed to decrypt owner GitHub token for repo %s during triage.",
            parsed_repo_id,
        )
        return None


async def set_triage_status(
    issue_id: uuid.UUID, status_value: str, reason: str | None = None
) -> None:
    """Persist latest background triage job state in Redis with in-memory fallback."""
    payload: dict[str, str | None] = {"status": status_value, "reason": reason}
    key = f"triage_status:{issue_id}"
    _triage_status_fallback[str(issue_id)] = payload

    client = _get_redis_client()
    if client is None:
        return
    try:
        await client.set(key, json.dumps(payload), ex=_TRIAGE_STATUS_TTL_SECONDS)
    except (RedisError, OSError) as exc:
        logger.warning("Failed to store triage status in Redis (%s).", type(exc).__name__)


async def get_triage_status(issue_id: uuid.UUID) -> dict[str, str | None] | None:
    """Retrieve latest background triage job state from Redis or in-memory fallback."""
    client = _get_redis_client()
    if client is not None:
        try:
            raw = await client.get(f"triage_status:{issue_id}")
            if raw:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
        except (RedisError, OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to read triage status from Redis (%s).", type(exc).__name__)
    return _triage_status_fallback.get(str(issue_id))


async def run_issue_triage(
    repo_id: uuid.UUID | str,
    owner: str,
    repo: str,
    issue_number: int,
    title: str,
    body: str,
    github_token: str | None = None,
) -> IssueTriage | None:
    """Runs the async Groq triage workflow on an issue and saves results only on success."""
    issue_record: IssueTriage | None = None
    with Session(engine) as db_session:
        try:
            issue_record = (
                db_session.query(IssueTriage)
                .filter(
                    IssueTriage.repo_id == repo_id,
                    IssueTriage.issue_number == issue_number,
                )
                .first()
            )

            if not issue_record:
                issue_record = IssueTriage(
                    repo_id=repo_id,
                    issue_number=issue_number,
                    title=title or "Untitled",
                    body=body or "",
                    github_created_at=datetime.datetime.utcnow(),
                )
                db_session.add(issue_record)
                db_session.commit()
                db_session.refresh(issue_record)

            await set_triage_status(issue_record.id, "running")

            resolved_token = github_token or _resolve_repo_owner_token(db_session, repo_id)
            if not resolved_token:
                logger.warning(
                    "Owner GitHub OAuth token unavailable for repo %s during triage; skipping GitHub duplicate lookup.",
                    repo_id,
                )

            triage_result = await run_triage_workflow(
                issue_number=issue_number,
                title=title or "Untitled",
                body=body or "No description",
                repo_owner=owner,
                repo_name=repo,
                github_token=resolved_token,
            )

            issue_record.priority = triage_result.priority
            issue_record.is_duplicate = triage_result.is_duplicate
            issue_record.duplicate_issue_number = triage_result.duplicate_issue_number
            issue_record.missing_information = triage_result.missing_information
            issue_record.suggested_labels = triage_result.suggested_labels
            issue_record.rationale = triage_result.rationale
            issue_record.suggested_maintainer_response = (
                triage_result.suggested_maintainer_response
            )
            issue_record.triaged_at = datetime.datetime.utcnow()

            db_session.add(issue_record)
            db_session.commit()
            db_session.refresh(issue_record)
            await set_triage_status(issue_record.id, "succeeded")
            return issue_record

        except Exception as exc:
            if isinstance(exc, GroqClientError):
                logger.error(
                    "Groq triage error for issue #%s (%s).",
                    issue_number,
                    type(exc).__name__,
                )
            else:
                logger.error(
                    "Unexpected error during triage for issue #%s (%s).",
                    issue_number,
                    type(exc).__name__,
                )
            if issue_record is not None:
                await set_triage_status(
                    issue_record.id, "failed", _classify_triage_error(exc)
                )
            return None
