# Skill: GitHub Integration and Triage

## Purpose
Standardize GitHub REST API interactions, repository onboarding, issue syncing, webhook ingestion, and deterministic triage field normalization in IssuePilot.

## Scope
Applies to `backend/app/services/github.py`, `backend/app/services/sync.py`, `backend/app/services/triage.py`, `backend/app/routers/repos.py`, `backend/app/routers/webhooks.py`, and `backend/app/routers/issues.py`. Inherits `skills/project-standards.md`, `skills/backend-development.md`, and `skills/security.md`.

## Mandatory Rules
1. **GitHub REST API Client (`github.py`):**
   - Always send `"Accept": "application/vnd.github+json"` and `"X-GitHub-Api-Version": "2022-11-28"`.
   - Validate and strip PATs (`clean_pat.isascii()`) before creating `httpx.AsyncClient`.
   - Filter out pull requests when calling `/repos/{owner}/{repo}/issues` via `"pull_request" not in item`.
   - Clean search queries in `search_issues` (strip quotes) and handle non-200 search responses gracefully so agent tools do not crash the triage pipeline.
2. **Repository Connection & Sync (`repos.py`, `sync.py`):**
   - Verify repository access and retrieve `github_id` from `https://api.github.com/repos/{owner}/{name}` before creating or reactivating a `Repository` record.
   - Normalize issue timestamps with `datetime.fromisoformat(...replace("Z", "+00:00"))` and fall back to `datetime.datetime.utcnow()` on parse failure; normalize missing `body` to `""`.
   - Only trigger `run_issue_triage` for issues where `triaged_at` is `None`.
3. **Webhook Ingestion (`webhooks.py`):**
   - Process only `x_github_event == "issues"` for actions in `["opened", "edited"]`.
   - Verify the target repository exists in PostgreSQL with `is_active == True`.
   - On `"edited"`, update `title`, `body`, `state`, and reset `triaged_at = None` before queuing `run_issue_triage`.
4. **Triage Classification & Normalization Rules:**
   - Priorities must strictly belong to `PriorityEnum`: `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` (see `backend/app/agent/nodes.py` criteria).
   - `missing_information` must be empty (`[]`) when `is_missing_info` is `False`.
   - `duplicate_issue_number` may only be set when grounded in actual `github_search_issues` results.
   - Keep `rationale` structured under `### Duplicate Status`, `### Missing Information`, and `### Priority & Labels` so the dashboard and "Copy Summary" UI remain consistent.

## Workflow
1. Read `skills/project-standards.md` and `skills/backend-development.md`.
2. Inspect `github.py`, `sync.py`, `webhooks.py`, and `triage.py` to trace the full lifecycle from GitHub payload to `IssueTriage` persistence.
3. Implement changes preserving PR filtering, null-body handling, timestamp parsing, and async client cleanup.
4. Verify API payloads and background triage state transitions.

## Completion Checklist
- [ ] GitHub API calls filter out pull requests and close `httpx.AsyncClient`.
- [ ] PATs are sanitized and ASCII-validated before use.
- [ ] Webhook handler restricts to `issues` (`opened`/`edited`) for active repos.
- [ ] Normalized `IssueTriage` fields (`priority`, `is_duplicate`, `missing_information`, `suggested_labels`, `triaged_at`) match `models.py`.
