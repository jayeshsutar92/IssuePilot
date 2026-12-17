import datetime
import json
import logging
import uuid
from typing import Optional

from google.adk.runners import InMemoryRunner
from google.genai import types
from redis.exceptions import RedisError
from sqlmodel import Session

from app.agent.agent import app as adk_app
from app.database import engine
from app.models import IssueTriage
from app.security import _get_redis_client

logger = logging.getLogger(__name__)

_TRIAGE_STATUS_TTL_SECONDS = 3600
_triage_status_fallback: dict[str, dict[str, Optional[str]]] = {}


def _classify_triage_error(exc: Exception) -> str:
    """Map internal AI/runtime exceptions to sanitized client-safe failure reasons."""
    msg = str(exc)
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
        return "AI provider rate limit or quota exceeded."
    if "API key" in msg or "API_KEY" in msg or "401" in msg or "403" in msg:
        return "AI provider authentication failed."
    return "Triage execution failed."


async def set_triage_status(
    issue_id: uuid.UUID, status_value: str, reason: Optional[str] = None
) -> None:
    """Persist latest background triage job state in Redis with in-memory fallback."""
    payload: dict[str, Optional[str]] = {"status": status_value, "reason": reason}
    key = f"triage_status:{issue_id}"
    _triage_status_fallback[str(issue_id)] = payload

    client = _get_redis_client()
    if client is None:
        return
    try:
        await client.set(key, json.dumps(payload), ex=_TRIAGE_STATUS_TTL_SECONDS)
    except (RedisError, OSError) as exc:
        logger.warning("Failed to store triage status in Redis (%s).", type(exc).__name__)


async def get_triage_status(issue_id: uuid.UUID) -> Optional[dict[str, Optional[str]]]:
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
) -> IssueTriage | None:
    """Runs the ADK agent workflow to triage an issue and saves analysis only on success."""
    issue_record: IssueTriage | None = None
    with Session(engine) as db_session:
        try:
            # 1. Fetch or create the issue record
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

            # 2. Setup the ADK Workflow runner
            runner = InMemoryRunner(app=adk_app)

            # Create the ADK session with a unique user_id to isolate memory
            unique_user_id = f"issue_{issue_number}_{uuid.uuid4().hex[:6]}"
            adk_session = await runner.session_service.create_session(
                app_name="app",
                user_id=unique_user_id,
            )

            # Format input payload safely
            input_data = {
                "issue_number": issue_number,
                "title": title or "Untitled",
                "body": body or "No description",
                "owner": owner,
                "repo": repo,
            }

            # Run the workflow
            output_result = None
            async for event in runner.run_async(
                user_id=unique_user_id,
                session_id=adk_session.id,
                new_message=types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=json.dumps(input_data))],
                ),
            ):
                if event.output is not None:
                    output_result = event.output

            if output_result:
                # Extract data from Pydantic model or dict
                if hasattr(output_result, "model_dump"):
                    data = output_result.model_dump()
                elif isinstance(output_result, dict):
                    data = output_result
                else:
                    data = {}

                if data:
                    issue_record.priority = data.get("priority")
                    issue_record.is_duplicate = data.get("is_duplicate", False)
                    issue_record.duplicate_issue_number = data.get("duplicate_issue_number")
                    issue_record.missing_information = data.get("missing_information", [])
                    issue_record.suggested_labels = data.get("suggested_labels", [])
                    issue_record.rationale = data.get("rationale")
                    issue_record.suggested_maintainer_response = data.get(
                        "suggested_maintainer_response"
                    )
                    issue_record.triaged_at = datetime.datetime.utcnow()

                    db_session.add(issue_record)
                    db_session.commit()
                    db_session.refresh(issue_record)
                    await set_triage_status(issue_record.id, "succeeded")
                    return issue_record

            await set_triage_status(
                issue_record.id, "failed", "Triage workflow returned empty output."
            )
            return issue_record
        except Exception as exc:
            logger.error(
                "Error during triage for issue #%s (%s)",
                issue_number,
                type(exc).__name__,
                exc_info=True,
            )
            if issue_record is not None:
                await set_triage_status(
                    issue_record.id, "failed", _classify_triage_error(exc)
                )
            return None
