# Skill: Security

## Purpose
Enforce mandatory security engineering rules across FastAPI backend routes, Next.js frontend components, PostgreSQL/Redis data access, GitHub integrations, and Google ADK AI workflows in IssuePilot.

## Scope
Applies to environment configs (`.env`, `.env.example`), `backend/app/config.py`, `backend/app/main.py`, `backend/app/database.py`, `backend/app/routers/`, `backend/app/services/`, `backend/app/agent/`, and `frontend/src/`. Inherits `skills/project-standards.md`.

## Mandatory Rules

### 1. Secrets & Configuration
- **Never hardcode secrets:** Never hardcode API keys (`GOOGLE_API_KEY`, `GEMINI_API_KEY`), GitHub tokens (`GITHUB_PAT`), webhook secrets (`webhook_secret`), database URLs (`DATABASE_URL`), or Redis credentials (`REDIS_URL`).
- **Environment-only secrets & log hygiene:** Read all secrets from environment variables. Ensure `.env` remains gitignored (`.gitignore`, `.ignore`) and never print, log, or echo secret values in logs, error responses, or terminal output.
- **Explicit key precedence:** Clearly handle and document environment variable precedence (e.g., `GOOGLE_API_KEY` vs `GEMINI_API_KEY` on Render and in `backend/app/agent/agent.py`) so production does not silently fall back to an invalid or stale key.
- **PAT sanitization:** Strip whitespace and validate `.isascii()` on GitHub PATs (`backend/app/services/github.py`) without leaking raw tokens in errors.

### 2. Input Validation & Injection Defense
- **Strict FastAPI boundary validation:** Validate all incoming request bodies, query parameters, and headers using strict Pydantic schemas (`extra="forbid"` where appropriate) and reject unexpected fields.
- **Webhook signature verification:** Verify GitHub webhook signatures (`X-Hub-Signature-256`) using constant-time comparison (`hmac.compare_digest`) against `Repository.webhook_secret` before processing any webhook payload in `backend/app/routers/webhooks.py`.
- **Parameterized database queries only:** NEVER construct SQL queries using string formatting or concatenation. Always use parameterized queries or SQLModel/SQLAlchemy ORM methods.
- **Untrusted GitHub input & XSS defense:** Treat all external GitHub issue titles, bodies, comments, and search snippets as untrusted input. Never render raw unsanitized HTML or unsafe markdown directly in the Next.js frontend (never use `dangerouslySetInnerHTML`).

### 3. Authentication, Ownership & Session Isolation
- **Endpoint authorization:** Enforce authentication and authorization checks on all non-public endpoints.
- **IDOR prevention:** Scope repository and issue triage queries strictly to authorized resources rather than trusting arbitrary IDs from client payloads, and never expose `webhook_secret` or PATs in API responses (`RepoResponse`).
- **Isolated sessions across background tasks & ADK runs:** Open isolated database sessions (`with Session(engine)`) for background tasks (`backend/app/services/triage.py`) and generate unique session/user IDs for every Google ADK workflow execution (`InMemoryRunner`) so issue context cannot leak across repositories or concurrent runs.

### 4. Rate Limiting & Abuse Prevention
- **Rate limits on costly endpoints:** Enforce rate limits on GitHub sync routes, webhook endpoints, and LLM-triggering triage endpoints (`POST /api/repos/connect`, `POST /api/webhooks/github`, `POST /api/issues/{issue_id}/triage`) to prevent abuse, quota exhaustion (`429 RESOURCE_EXHAUSTED`), and cost spikes.
- **Payload size limits:** Enforce maximum request body sizes on incoming API and webhook requests.

### 5. AI & Google ADK Guardrails
- **Prompt injection boundary:** Keep system instructions strictly separated from untrusted GitHub issue content (`backend/app/agent/nodes.py`).
- **Strict output validation:** Validate all Gemini 2.5 Flash / Google ADK structured outputs against strict Pydantic schemas (`DuplicateCheckResult`, `MissingInfoResult`, `LabelPriorityResult`, `IssueTriageResult` in `backend/app/agent/schemas.py`) before saving to PostgreSQL or returning to the frontend.
- **Least-privilege tools:** Grant ADK agents minimum required permissions—keep tools read-only or strictly scoped (`github_search_issues` in `backend/app/agent/tools.py`) so an agent cannot mutate repositories, delete data, or execute arbitrary actions without explicit design and approval.
- **Graceful AI failure handling:** Handle Gemini API failures (invalid keys, quota exhaustion, timeouts) gracefully without crashing background workers or leaking internal error details.

### 6. Error Handling & CORS
- **Sanitized client errors:** Return generic, standardized error messages to clients. Never expose stack traces, SQL errors, API keys, or internal file paths in API responses.
- **Strict CORS origins:** Restrict CORS `allow_origins` in `backend/app/main.py` to explicit frontend URLs from environment config (e.g., the Vercel production URL `https://issue-pilot-psi.vercel.app` and `http://localhost:3000` for dev); never use `*` in production.
- **Safe JSON serialization:** Serialize complex types (`UUID`, `datetime`, `Enum`) safely using FastAPI's `jsonable_encoder` so serialization errors do not trigger unhandled 500s or leak tracebacks.

### 7. Dependency, Container & Git Hygiene
- Do not commit or push changes to version control unless explicitly instructed.
- Do not introduce unvetted dependencies or hardcode production credentials in `docker-compose.yml` or Dockerfiles.

## Workflow
1. Read `skills/project-standards.md` and inspect all target routes, models, ADK agents, and frontend components before making changes.
2. Verify env var handling, Pydantic validation, CORS/auth boundaries, and untrusted input flows on every modified path.
3. Verify `.env`, `.gitignore`, and `.ignore` remain intact and untracked before finishing.
4. Complete the Pre-Completion Security Check below before reporting completion.

## Completion Checklist (Pre-Completion Security Check)
- [ ] No secrets, tokens, or `.env` files are staged, committed, hardcoded, or logged.
- [ ] Every new or modified endpoint validates input strictly, verifies webhook signatures (if applicable), enforces rate/size limits, and scopes resource access properly.
- [ ] No raw SQL string interpolation, unsanitized HTML rendering, or unvalidated LLM output exists.
- [ ] CORS `allow_origins` is restricted to explicit allowed origins (never `*` in production) and error responses omit internal stack traces/paths.
- [ ] Complex types (`UUID`, `datetime`, `Enum`) in manual `JSONResponse` payloads use `jsonable_encoder`.
- [ ] No changes are committed or pushed to version control unless explicitly instructed.
