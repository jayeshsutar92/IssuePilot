from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

GoodFirstIssueCategory = Literal[
    "Docs",
    "Test",
    "Small Bug",
    "Config/Chore",
    "UI",
    "Unclassified",
]


class GoodFirstIssueScanRequest(BaseModel):
    """Validated request payload for scanning a repository's beginner-friendly issues."""

    model_config = ConfigDict(extra="forbid")

    owner: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    max_issues: int = Field(default=30, ge=5, le=100)

    @field_validator("owner", "name", mode="before")
    @classmethod
    def _strip_repo_segment(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("owner", "name")
    @classmethod
    def _reject_dot_segments(cls, value: str) -> str:
        if value in {".", ".."}:
            raise ValueError("Invalid repository identifier segment.")
        return value


class CandidateGoodFirstIssue(BaseModel):
    """Normalized open issue candidate produced by deterministic pre-filtering."""

    issue_number: int
    title: str
    url: str
    body_preview: str = Field(max_length=600)
    labels: list[str] = Field(default_factory=list)
    comments_count: int = Field(ge=0)
    is_labeled_gfi: bool
    created_at: str
    updated_at: str


class GoodFirstIssueItem(BaseModel):
    """Final Good First Issue assessment schema populated by the AI evaluator."""

    issue_number: int
    title: str
    url: str
    labels: list[str] = Field(default_factory=list)
    category: GoodFirstIssueCategory = "Unclassified"
    beginner_score: int = Field(ge=1, le=10)
    why_good_first_issue: str
    watch_out_for: str | None = None
    is_labeled_gfi: bool
