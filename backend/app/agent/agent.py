import asyncio
import logging

from app.agent.groq_client import GroqClient, GroqClientError
from app.agent.nodes import (
    run_duplicate_detector,
    run_label_priority_predictor,
    run_missing_info_checker,
)
from app.agent.schemas import (
    DuplicateCheckResult,
    IssueTriageResult,
    LabelPriorityResult,
    MissingInfoResult,
    PriorityEnum,
)

logger = logging.getLogger(__name__)


def _safe_priority(value: object) -> PriorityEnum:
    try:
        return PriorityEnum(value)
    except Exception:
        return PriorityEnum.LOW


async def run_triage_workflow(
    *,
    issue_number: int,
    title: str,
    body: str,
    repo_owner: str,
    repo_name: str,
    github_token: str | None = None,
    client: GroqClient | None = None,
) -> IssueTriageResult:
    """Run duplicate, missing-info, and label/priority analyses concurrently via asyncio.gather."""
    owns_client = client is None
    active_client = client or GroqClient()

    try:
        dup_outcome, info_outcome, label_outcome = await asyncio.gather(
            run_duplicate_detector(
                repo_owner=repo_owner,
                repo_name=repo_name,
                issue_title=title,
                issue_body=body,
                github_token=github_token,
                issue_number=issue_number,
                client=active_client,
            ),
            run_missing_info_checker(
                issue_title=title,
                issue_body=body,
                client=active_client,
            ),
            run_label_priority_predictor(
                issue_title=title,
                issue_body=body,
                client=active_client,
            ),
            return_exceptions=True,
        )
    finally:
        if owns_client:
            await active_client.close()

    outcomes = (dup_outcome, info_outcome, label_outcome)
    exceptions = [item for item in outcomes if isinstance(item, BaseException)]
    if len(exceptions) == len(outcomes):
        first_exc = exceptions[0]
        if isinstance(first_exc, GroqClientError):
            raise first_exc
        raise GroqClientError("All triage branches failed.") from first_exc

    if isinstance(dup_outcome, BaseException):
        logger.warning(
            "Duplicate detector failed for issue #%s (%s); continuing with degraded result.",
            issue_number,
            type(dup_outcome).__name__,
        )
        dup_result = DuplicateCheckResult(
            is_duplicate=False,
            duplicate_issue_number=None,
            rationale="Duplicate check could not be completed for this run.",
        )
    else:
        dup_result = dup_outcome

    if isinstance(info_outcome, BaseException):
        logger.warning(
            "Missing info checker failed for issue #%s (%s); continuing with degraded result.",
            issue_number,
            type(info_outcome).__name__,
        )
        info_result = MissingInfoResult(
            is_missing_info=False,
            missing_fields=[],
            rationale="Missing information check could not be completed for this run.",
        )
    else:
        info_result = info_outcome

    if isinstance(label_outcome, BaseException):
        logger.warning(
            "Label/priority predictor failed for issue #%s (%s); continuing with degraded result.",
            issue_number,
            type(label_outcome).__name__,
        )
        label_result = LabelPriorityResult(
            suggested_labels=[],
            priority=PriorityEnum.LOW,
            rationale="Priority and label prediction could not be completed for this run.",
            suggested_response=(
                "Thank you for reporting this issue. A maintainer will review it shortly."
            ),
        )
    else:
        label_result = label_outcome

    priority = _safe_priority(label_result.priority)
    missing_fields = info_result.missing_fields if info_result.is_missing_info else []

    combined_rationale = (
        f"### Duplicate Status\n"
        f"- Duplicate? {dup_result.is_duplicate}\n"
        f"- Duplicate Issue: #{dup_result.duplicate_issue_number if dup_result.duplicate_issue_number else 'N/A'}\n"
        f"- Rationale: {dup_result.rationale or 'N/A'}\n\n"
        f"### Missing Information\n"
        f"- Missing Info? {info_result.is_missing_info}\n"
        f"- Missing Fields: {', '.join(missing_fields) if missing_fields else 'None'}\n"
        f"- Rationale: {info_result.rationale or 'N/A'}\n\n"
        f"### Priority & Labels\n"
        f"- Recommended Priority: {priority.value}\n"
        f"- Suggested Labels: {', '.join(label_result.suggested_labels) if label_result.suggested_labels else 'None'}\n"
        f"- Rationale: {label_result.rationale or 'N/A'}"
    )

    logger.info(
        "Triage completed for Issue #%s. Priority: %s, Duplicate: %s",
        issue_number,
        priority.value,
        dup_result.is_duplicate,
    )

    return IssueTriageResult(
        issue_number=issue_number,
        title=title or "Untitled",
        priority=priority,
        is_duplicate=dup_result.is_duplicate,
        duplicate_issue_number=dup_result.duplicate_issue_number,
        missing_information=missing_fields,
        suggested_labels=label_result.suggested_labels,
        rationale=combined_rationale,
        suggested_maintainer_response=label_result.suggested_response,
    )
