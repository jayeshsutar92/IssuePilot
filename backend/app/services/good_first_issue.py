import datetime
import json
import logging
import re
from collections.abc import Sequence
from typing import Any

from pydantic import ValidationError
from redis.exceptions import RedisError

from app.agent.good_first_issue import evaluate_good_first_issues_with_status
from app.schemas.good_first_issue import CandidateGoodFirstIssue, GoodFirstIssueItem
from app.security import _get_redis_client
from app.services.github import GitHubClient

logger = logging.getLogger(__name__)

_STARTER_LABELS = frozenset(
    {
        "good first issue",
        "good-first-issue",
        "help wanted",
        "documentation",
        "docs",
        "easy",
        "beginner",
        "first-timers-only",
    }
)
_MAX_COMMENTS_THRESHOLD = 10
_BODY_PREVIEW_MAX_CHARS = 600
_GFI_CACHE_TTL_SECONDS = 2700  # 45 minutes (within 30-60 min caching window)
_REPO_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


class GoodFirstIssueScanError(RuntimeError):
    """Sanitized error raised when fetching candidate issues from GitHub fails."""


def _validate_repo_segment(segment: str, field_name: str) -> str:
    cleaned = (segment or "").strip()
    if not cleaned or cleaned in {".", ".."} or not _REPO_SEGMENT_RE.match(cleaned):
        raise ValueError(f"Invalid repository {field_name}.")
    return cleaned


def _extract_label_names(raw_labels: Any) -> list[str]:
    if not isinstance(raw_labels, list):
        return []
    names: list[str] = []
    for item in raw_labels:
        if isinstance(item, dict):
            raw_name = item.get("name")
        elif isinstance(item, str):
            raw_name = item
        else:
            raw_name = None
        if isinstance(raw_name, str):
            cleaned = raw_name.strip()
            if cleaned:
                names.append(cleaned)
    return names


def _sanitize_issue_url(raw_issue: dict[str, Any]) -> str:
    candidate = raw_issue.get("html_url") or raw_issue.get("url") or ""
    if not isinstance(candidate, str):
        return ""
    cleaned = candidate.strip()
    if cleaned.startswith(("https://", "http://")):
        return cleaned
    return ""


def _truncate_body_preview(raw_body: Any) -> str:
    if not isinstance(raw_body, str):
        return ""
    cleaned = raw_body.strip()
    if len(cleaned) <= _BODY_PREVIEW_MAX_CHARS:
        return cleaned
    return cleaned[:_BODY_PREVIEW_MAX_CHARS]


def _parse_iso_timestamp(value: str) -> float:
    if not value:
        return 0.0
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return 0.0


def build_candidates_cache_key(
    owner: str, name: str, cache_scope: str | None = None
) -> str:
    """Build normalized Redis key for cached deterministic Good First Issue candidates."""
    base_key = f"gfi:candidates:{owner.strip().lower()}:{name.strip().lower()}"
    if cache_scope:
        return f"{base_key}:{cache_scope.strip()}"
    return base_key


def build_evaluated_cache_key(
    owner: str, name: str, cache_scope: str | None = None
) -> str:
    """Build normalized Redis key for cached AI-evaluated Good First Issue results."""
    base_key = f"gfi:evaluated:{owner.strip().lower()}:{name.strip().lower()}"
    if cache_scope:
        return f"{base_key}:{cache_scope.strip()}"
    return base_key


def filter_candidate_issues(
    raw_issues: Sequence[dict[str, Any]],
    *,
    max_issues: int | None = None,
) -> list[CandidateGoodFirstIssue]:
    """Deterministically exclude PRs, assigned, locked, and high-comment threads; tag & sort survivors."""
    candidates: list[CandidateGoodFirstIssue] = []

    for issue in raw_issues:
        if not isinstance(issue, dict):
            continue

        # Exclude Pull Requests, assigned issues, locked threads, and high-debate issues
        if "pull_request" in issue:
            continue
        if issue.get("assignees") or issue.get("assignee") is not None:
            continue
        if issue.get("locked") is True:
            continue

        try:
            comments_count = max(0, int(issue.get("comments") or 0))
        except (TypeError, ValueError):
            comments_count = 0
        if comments_count > _MAX_COMMENTS_THRESHOLD:
            continue

        issue_number = issue.get("number")
        if not isinstance(issue_number, int) or issue_number < 1:
            continue

        label_names = _extract_label_names(issue.get("labels"))
        is_labeled_gfi = any(lbl.casefold() in _STARTER_LABELS for lbl in label_names)

        candidates.append(
            CandidateGoodFirstIssue(
                issue_number=issue_number,
                title=str(issue.get("title") or "Untitled").strip() or "Untitled",
                url=_sanitize_issue_url(issue),
                body_preview=_truncate_body_preview(issue.get("body")),
                labels=label_names,
                comments_count=comments_count,
                is_labeled_gfi=is_labeled_gfi,
                created_at=str(issue.get("created_at") or ""),
                updated_at=str(issue.get("updated_at") or ""),
            )
        )

    # Labeled starter issues first, then most recently updated issues descending
    candidates.sort(
        key=lambda item: (
            not item.is_labeled_gfi,
            -_parse_iso_timestamp(item.updated_at),
        )
    )

    if max_issues is not None:
        return candidates[:max_issues]
    return candidates


async def _read_cached_candidates(
    cache_key: str, max_issues: int
) -> list[CandidateGoodFirstIssue] | None:
    """Read deterministic scan candidates from Redis, degrading safely on errors."""
    redis_client = _get_redis_client()
    if redis_client is None:
        return None

    try:
        raw_payload = await redis_client.get(cache_key)
        if not raw_payload:
            return None
        parsed = json.loads(raw_payload)
        if not isinstance(parsed, dict):
            return None
        if parsed.get("max_issues") != max_issues:
            return None
        items = parsed.get("candidates")
        if not isinstance(items, list):
            return None
        return [CandidateGoodFirstIssue.model_validate(item) for item in items]
    except (RedisError, OSError, RuntimeError, json.JSONDecodeError, ValidationError) as exc:
        logger.warning(
            "Redis read failed for GFI candidate cache (%s); bypassing cache.",
            type(exc).__name__,
        )
        return None


async def _write_cached_candidates(
    cache_key: str,
    max_issues: int,
    candidates: list[CandidateGoodFirstIssue],
) -> None:
    """Write deterministic scan candidates to Redis with TTL, degrading safely on errors."""
    redis_client = _get_redis_client()
    if redis_client is None:
        return

    payload = {
        "max_issues": max_issues,
        "candidates": [candidate.model_dump() for candidate in candidates],
    }
    try:
        await redis_client.set(
            cache_key,
            json.dumps(payload),
            ex=_GFI_CACHE_TTL_SECONDS,
        )
    except (RedisError, OSError, RuntimeError, TypeError) as exc:
        logger.warning(
            "Redis write failed for GFI candidate cache (%s); continuing without cache.",
            type(exc).__name__,
        )


async def scan_good_first_issue_candidates(
    owner: str,
    name: str,
    *,
    github_token: str,
    max_issues: int = 30,
    cache_scope: str | None = None,
) -> list[CandidateGoodFirstIssue]:
    """Fetch open issues using the caller's OAuth token, apply deterministic filters, and cache."""
    clean_owner = _validate_repo_segment(owner, "owner")
    clean_name = _validate_repo_segment(name, "name")
    if not github_token or not github_token.strip():
        raise ValueError("Authenticated GitHub token is required.")

    bounded_max = max(5, min(int(max_issues), 100))
    cache_key = build_candidates_cache_key(clean_owner, clean_name, cache_scope=cache_scope)

    cached = await _read_cached_candidates(cache_key, bounded_max)
    if cached is not None:
        return cached

    client = GitHubClient(pat=github_token)
    try:
        raw_issues = await client.get_repository_issues(
            owner=clean_owner,
            repo=clean_name,
            state="open",
            per_page=bounded_max,
        )
    except ValueError:
        raise
    except Exception as exc:
        logger.warning(
            "Failed to fetch open issues for %s/%s during GFI scan (%s).",
            clean_owner,
            clean_name,
            type(exc).__name__,
        )
        raise GoodFirstIssueScanError(
            "Failed to fetch open issues from GitHub for this repository."
        ) from exc
    finally:
        await client.close()

    candidates = filter_candidate_issues(raw_issues, max_issues=bounded_max)
    await _write_cached_candidates(cache_key, bounded_max, candidates)
    return candidates


async def _read_cached_evaluated(
    cache_key: str, max_issues: int
) -> list[GoodFirstIssueItem] | None:
    """Read AI-evaluated Good First Issue results from Redis, degrading safely on errors."""
    redis_client = _get_redis_client()
    if redis_client is None:
        return None

    try:
        raw_payload = await redis_client.get(cache_key)
        if not raw_payload:
            return None
        parsed = json.loads(raw_payload)
        if not isinstance(parsed, dict):
            return None
        if parsed.get("max_issues") != max_issues:
            return None
        items = parsed.get("items")
        if not isinstance(items, list):
            return None
        return [GoodFirstIssueItem.model_validate(item) for item in items]
    except (RedisError, OSError, RuntimeError, json.JSONDecodeError, ValidationError) as exc:
        logger.warning(
            "Redis read failed for GFI evaluated cache (%s); bypassing cache.",
            type(exc).__name__,
        )
        return None


async def _write_cached_evaluated(
    cache_key: str,
    max_issues: int,
    items: list[GoodFirstIssueItem],
) -> None:
    """Write AI-evaluated Good First Issue results to Redis with TTL, degrading safely on errors."""
    redis_client = _get_redis_client()
    if redis_client is None:
        return

    payload = {
        "max_issues": max_issues,
        "items": [item.model_dump() for item in items],
    }
    try:
        await redis_client.set(
            cache_key,
            json.dumps(payload),
            ex=_GFI_CACHE_TTL_SECONDS,
        )
    except (RedisError, OSError, RuntimeError, TypeError) as exc:
        logger.warning(
            "Redis write failed for GFI evaluated cache (%s); continuing without cache.",
            type(exc).__name__,
        )


async def get_cached_good_first_issues(
    owner: str,
    name: str,
    *,
    max_issues: int = 30,
    user_scope: str | None = None,
) -> list[GoodFirstIssueItem] | None:
    """Return cached GFI results for the caller's private scope or verified public repos."""
    clean_owner = _validate_repo_segment(owner, "owner")
    clean_name = _validate_repo_segment(name, "name")
    bounded_max = max(5, min(int(max_issues), 100))

    if user_scope:
        user_key = build_evaluated_cache_key(
            clean_owner, clean_name, cache_scope=user_scope
        )
        scoped_hit = await _read_cached_evaluated(user_key, bounded_max)
        if scoped_hit is not None:
            return scoped_hit

    public_key = build_evaluated_cache_key(clean_owner, clean_name, cache_scope=None)
    return await _read_cached_evaluated(public_key, bounded_max)


async def find_good_first_issues(
    owner: str,
    name: str,
    *,
    github_token: str,
    max_issues: int = 30,
    cache_scope: str | None = None,
) -> list[GoodFirstIssueItem]:
    """Return cached or freshly scanned and Groq-evaluated beginner-friendly issues."""
    clean_owner = _validate_repo_segment(owner, "owner")
    clean_name = _validate_repo_segment(name, "name")
    if not github_token or not github_token.strip():
        raise ValueError("Authenticated GitHub token is required.")

    bounded_max = max(5, min(int(max_issues), 100))
    evaluated_key = build_evaluated_cache_key(clean_owner, clean_name, cache_scope=cache_scope)

    cached_items = await _read_cached_evaluated(evaluated_key, bounded_max)
    if cached_items is not None:
        return cached_items

    candidates = await scan_good_first_issue_candidates(
        clean_owner,
        clean_name,
        github_token=github_token,
        max_issues=bounded_max,
        cache_scope=cache_scope,
    )
    items, used_fallback = await evaluate_good_first_issues_with_status(candidates)
    if not used_fallback:
        await _write_cached_evaluated(evaluated_key, bounded_max, items)
    return items
