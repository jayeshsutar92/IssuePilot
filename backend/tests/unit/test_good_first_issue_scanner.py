from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError
from redis.exceptions import RedisError

from app.schemas.good_first_issue import (
    GoodFirstIssueItem,
    GoodFirstIssueScanRequest,
)
from app.services.good_first_issue import (
    filter_candidate_issues,
    scan_good_first_issue_candidates,
)


def test_scan_request_trims_and_enforces_bounds() -> None:
    req = GoodFirstIssueScanRequest(owner="  octocat ", name=" hello-world ", max_issues=30)
    assert req.owner == "octocat"
    assert req.name == "hello-world"
    assert req.max_issues == 30

    with pytest.raises(ValidationError):
        GoodFirstIssueScanRequest(owner="octocat", name="repo", extra_field="nope")

    with pytest.raises(ValidationError):
        GoodFirstIssueScanRequest(owner="..", name="repo")

    with pytest.raises(ValidationError):
        GoodFirstIssueScanRequest(owner="octocat", name="repo", max_issues=4)

    with pytest.raises(ValidationError):
        GoodFirstIssueScanRequest(owner="octocat", name="repo", max_issues=101)


def test_good_first_issue_item_validates_score_and_category() -> None:
    item = GoodFirstIssueItem(
        issue_number=12,
        title="Fix typo in README",
        url="https://github.com/octocat/hello-world/issues/12",
        labels=["documentation"],
        category="Docs",
        beginner_score=9,
        why_good_first_issue="Self-contained markdown edit.",
        watch_out_for=None,
        is_labeled_gfi=True,
    )
    assert item.beginner_score == 9

    with pytest.raises(ValidationError):
        GoodFirstIssueItem(
            issue_number=12,
            title="Bad score",
            url="https://github.com/octocat/hello-world/issues/12",
            category="InvalidCategory",
            beginner_score=11,
            why_good_first_issue="Invalid",
            is_labeled_gfi=False,
        )


def test_filter_candidate_issues_excludes_ineligible_and_sorts_survivors() -> None:
    long_body = "A" * 750
    raw_issues = [
        # Excluded: Pull Request
        {
            "number": 1,
            "title": "Open PR",
            "html_url": "https://github.com/org/repo/pull/1",
            "body": "PR body",
            "labels": [{"name": "good first issue"}],
            "assignees": [],
            "locked": False,
            "comments": 0,
            "pull_request": {"url": "https://api.github.com/repos/org/repo/pulls/1"},
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-05T00:00:00Z",
        },
        # Excluded: Assigned
        {
            "number": 2,
            "title": "Assigned issue",
            "html_url": "https://github.com/org/repo/issues/2",
            "body": "Already taken",
            "labels": [{"name": "help wanted"}],
            "assignees": [{"login": "dev"}],
            "locked": False,
            "comments": 1,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-05T00:00:00Z",
        },
        # Excluded: Locked
        {
            "number": 3,
            "title": "Locked thread",
            "html_url": "https://github.com/org/repo/issues/3",
            "body": "Conversation locked",
            "labels": [{"name": "beginner"}],
            "assignees": [],
            "locked": True,
            "comments": 2,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-05T00:00:00Z",
        },
        # Excluded: comments > 10
        {
            "number": 4,
            "title": "Debate thread",
            "html_url": "https://github.com/org/repo/issues/4",
            "body": "Long architecture discussion",
            "labels": [{"name": "good first issue"}],
            "assignees": [],
            "locked": False,
            "comments": 11,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-05T00:00:00Z",
        },
        # Kept: Unlabeled recent issue (newer updated_at than #6, but must sort after labeled)
        {
            "number": 5,
            "title": "Update empty-state button padding",
            "html_url": "https://github.com/org/repo/issues/5",
            "body": long_body,
            "labels": [{"name": "ui"}],
            "assignees": [],
            "locked": False,
            "comments": 10,  # boundary: exactly 10 should be kept
            "created_at": "2026-01-02T00:00:00Z",
            "updated_at": "2026-01-10T00:00:00Z",
        },
        # Kept: Labeled starter issue (case-insensitive)
        {
            "number": 6,
            "title": "Add unit tests for health endpoint",
            "html_url": "https://github.com/org/repo/issues/6",
            "body": "Simple pytest case",
            "labels": [{"name": "Good First Issue"}],
            "assignees": [],
            "locked": False,
            "comments": 0,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-03T00:00:00Z",
        },
        # Kept: Older unlabeled issue
        {
            "number": 7,
            "title": "Clarify setup instructions",
            "html_url": "https://github.com/org/repo/issues/7",
            "body": None,
            "labels": [],
            "assignees": [],
            "locked": False,
            "comments": 0,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-04T00:00:00Z",
        },
    ]

    candidates = filter_candidate_issues(raw_issues)

    assert [c.issue_number for c in candidates] == [6, 5, 7]
    assert candidates[0].is_labeled_gfi is True
    assert candidates[1].is_labeled_gfi is False
    assert candidates[1].comments_count == 10
    assert len(candidates[1].body_preview) == 600
    assert candidates[2].is_labeled_gfi is False
    assert candidates[2].body_preview == ""


@pytest.mark.asyncio
async def test_scan_uses_redis_cache_and_degrades_gracefully_on_redis_failure() -> None:
    sample_raw = [
        {
            "number": 10,
            "title": "Add badge tooltip",
            "html_url": "https://github.com/org/repo/issues/10",
            "body": "Small UI polish",
            "labels": [{"name": "good-first-issue"}],
            "assignees": [],
            "locked": False,
            "comments": 1,
            "created_at": "2026-02-01T00:00:00Z",
            "updated_at": "2026-02-02T00:00:00Z",
        }
    ]

    mock_gh_client = MagicMock()
    mock_gh_client.get_repository_issues = AsyncMock(return_value=sample_raw)
    mock_gh_client.close = AsyncMock()

    # 1. Redis unavailable -> falls back to GitHubClient and still succeeds
    broken_redis = MagicMock()
    broken_redis.get = AsyncMock(side_effect=RedisError("connection refused"))
    broken_redis.set = AsyncMock(side_effect=RedisError("connection refused"))

    with (
        patch("app.services.good_first_issue._get_redis_client", return_value=broken_redis),
        patch("app.services.good_first_issue.GitHubClient", return_value=mock_gh_client) as gh_cls,
    ):
        result = await scan_good_first_issue_candidates(
            "Org", "Repo", github_token="gho_fake_token", max_issues=30
        )

    assert len(result) == 1
    assert result[0].issue_number == 10
    assert result[0].is_labeled_gfi is True
    gh_cls.assert_called_once_with(pat="gho_fake_token")
    mock_gh_client.close.assert_awaited_once()

    # 2. Redis write stores serialized payload without token; subsequent read hits cache
    stored_blobs: dict[str, str] = {}

    async def fake_set(key: str, val: str, ex: int | None = None) -> None:
        stored_blobs[key] = val

    async def fake_get(key: str) -> str | None:
        return stored_blobs.get(key)

    working_redis = MagicMock()
    working_redis.get = AsyncMock(side_effect=fake_get)
    working_redis.set = AsyncMock(side_effect=fake_set)

    mock_gh_client.get_repository_issues.reset_mock()
    with (
        patch("app.services.good_first_issue._get_redis_client", return_value=working_redis),
        patch("app.services.good_first_issue.GitHubClient", return_value=mock_gh_client),
    ):
        first = await scan_good_first_issue_candidates(
            "Org", "Repo", github_token="gho_fake_token", max_issues=30
        )
        second = await scan_good_first_issue_candidates(
            "Org", "Repo", github_token="gho_fake_token", max_issues=30
        )

    assert "gfi:candidates:org:repo" in stored_blobs
    assert "gho_fake_token" not in stored_blobs["gfi:candidates:org:repo"]
    assert first == second
    # GitHub API called only on cache miss
    mock_gh_client.get_repository_issues.assert_awaited_once()
