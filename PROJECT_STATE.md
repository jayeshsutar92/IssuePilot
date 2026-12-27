# PROJECT_STATE — IssuePilot

> **Living Execution Tracker & Agent Quick-Orientation Snapshot**  
> Read this file first before scanning the repository. Update it whenever a major milestone, architectural change, or deployment fix is completed.

---

## 1. Project Snapshot
- **Project:** IssuePilot — AI-powered GitHub Issue Triage Assistant
- **Current Status:** Full-stack GitHub OAuth App migration, pure async Groq (`openai/gpt-oss-120b`) triage pipeline migration, backend Good First Issue Finder, and `/explore` frontend UI complete; client-side `/explore` category filtering and expanded test coverage remain pending.
- **Live Deployment Targets:**
  - **Frontend (Vercel):** `https://issue-pilot-psi.vercel.app`
  - **Backend (Render):** `https://issuepilot.onrender.com`

---

## 2. Tech Stack & Core Architecture
- **Frontend:** Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, `next-themes` (`frontend/src/app/page.tsx`, `frontend/src/app/dashboard/page.tsx`)
- **Backend:** FastAPI, SQLModel / SQLAlchemy, HTTPX (`backend/app/main.py`, `routers/`, `services/`)
- **Data & Infra:** PostgreSQL 15 (`repositories`, `issue_triages` in `backend/app/models.py`), Redis 7 (provisioned in `docker-compose.yml` & `config.py`), Docker & Docker Compose
- **AI & External APIs:** Pure async Python + Groq SDK (`groq.AsyncGroq`, `openai/gpt-oss-120b`), `asyncio.gather()` parallel orchestration, GitHub REST API

**High-Level Data Flow:**
```text
GitHub Webhook / Manual Repo Connect & Sync (/api/webhooks/github, /api/repos/connect)
  -> FastAPI Router (validates request, persists initial row, dispatches BackgroundTasks)
  -> Background Triage Service (opens isolated Session(engine), decrypts owner OAuth token)
  -> Async Groq Triage Workflow (asyncio.gather: duplicate_detector + missing_info_checker + label_priority_predictor -> merge)
  -> PostgreSQL (repositories, issue_triages)
  -> FastAPI JSON API (jsonable_encoder + Cache-Control: no-store)
  -> Next.js Dashboard UI (KPI stats, filtered issue queue, priority badges, Copy Summary)
```

---

## 3. Completed Milestones & Checklist
### Verified & Implemented
- [x] **Core Backend & Persistence:** FastAPI app (`main.py`), PostgreSQL/SQLModel tables (`Repository`, `IssueTriage` in `models.py`), and REST routers (`/api/repos`, `/api/issues`, `/api/webhooks`).
- [x] **GitHub REST & Webhook Pipeline:** `GitHubClient` (`services/github.py`) with PAT trimming + `.isascii()` validation, PR filtering, initial repo sync (`services/sync.py`), and `issues` (`opened`/`edited`) webhook handling (`routers/webhooks.py`).
- [x] **Parallel ADK Triage Workflow:** 3-way parallel `LlmAgent` DAG (`agent/agent.py`, `nodes.py`) with Pydantic output schemas (`schemas.py`), token-bounded `github_search_issues` tool (`tools.py`), and offline mock fallback when `GITHUB_PAT` is absent.
- [x] **Background & Serialization Stability:** Isolated DB session (`Session(engine)`) and unique per-run ADK user/session IDs in `services/triage.py`; `jsonable_encoder` in `JSONResponse` (`routers/issues.py`) fixing `UUID` serialization errors; `Cache-Control: no-store` fixing stale `priority: null` responses.
- [x] **Frontend Dashboard & Live Routing:** Landing page (`/`), tabbed dashboard (`/dashboard`) with priority filtering, severity badges, one-click `"Copy Summary"`, dark/light mode (`ThemeToggle.tsx`), and `NEXT_PUBLIC_API_URL` resolution with Render production fallback.
- [x] **Containerization, Docs & Agent Tooling:** `docker-compose.yml`, Dockerfiles, ADK eval dataset (`backend/tests/eval/datasets/issues_eval.json`), `README.md`, `AGENTS.md`, and `skills/*.md`.

- [x] **Perimeter & Security Hardening (`H-1`–`H-5`):** Fail-closed `API_ACCESS_KEY` auth (`Authorization: Bearer` / `X-API-Key`) on `/api/repos` and `/api/issues` (`security.py`), mandatory `X-Hub-Signature-256` HMAC-SHA256 verification (`webhooks.py`), explicit `ALLOWED_ORIGINS` CORS + security headers (`main.py`, `frontend/next.config.ts`), 1 MB ASGI `MaxBodySizeMiddleware` + Redis sliding-window rate limiting, and strict `ConnectRepoRequest` validation + sanitized error handling (`repos.py`).
- [x] **Application & DB Hardening (`M-1`–`M-4`):** XML delimiter prompt-injection guardrails across ADK agents (`nodes.py`), isolated `Session(engine)` in `sync_repository_issues` (`sync.py`, `repos.py`), strict `uuid.UUID` / `PriorityEnum` / Pydantic webhook validation + global `@app.exception_handler(Exception)` (`issues.py`, `webhooks.py`, `main.py`), and `SQL_ECHO=false` + production `DATABASE_URL` credential validation + parameterized `${POSTGRES_PASSWORD}` in `docker-compose.yml` (`config.py`, `database.py`).
- [x] **Observability, UX & Build Hardening (`L-1`–`L-4`):** Explicit `GEMINI_API_KEY` vs `GOOGLE_API_KEY` precedence + production boot validation (`config.py`, `agent.py`, `main.py`), structured `logging` replacing `print()` + sanitized GitHub/sync errors (`github.py`, `sync.py`), `ManualTriageResponse` + Redis/fallback triage status tracking preserving prior valid results (`issues.py`, `triage.py`), and masked header status + read-only PAT copy + `npm ci` / `ARG NEXT_PUBLIC_API_URL` (`dashboard/page.tsx`, `frontend/Dockerfile`).
- [x] **GitHub OAuth Migration — Setup & Config:** Added `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_OAUTH_REDIRECT_URI`, `FRONTEND_URL`, `SESSION_JWT_SECRET`, `SESSION_JWT_EXPIRE_HOURS`, and `TOKEN_ENCRYPTION_KEY` loading and `ENVIRONMENT=production` fail-fast validation (`validate_oauth_settings`) in `backend/app/config.py`, plus placeholder defaults in `backend/.env.example`.
- [x] **GitHub OAuth Migration — Models & Security Utilities:** Added `cryptography` and `PyJWT` (`backend/requirements.txt`, `pyproject.toml`, `uv.lock`), implemented the `User` SQLModel table (`users`) and non-null `Repository.owner_user_id` FK (`backend/app/models.py`), and added Fernet token encryption (`encrypt_token` / `decrypt_token`) and HS256 JWT helpers (`create_session_jwt` / `verify_session_jwt`) in `backend/app/security.py`.

- [x] **GitHub OAuth Migration — Auth Routes & Session Cookies:** Created `backend/app/routers/auth.py` and mounted it in `backend/app/main.py` under `/api/auth` (`GET /github/login` with Redis/signed-cookie CSRF state, `GET /github/callback` exchanging code, encrypting token, upserting `User`, and setting `HttpOnly` JWT cookie, `GET /me` returning safe `AuthUserResponse`, and `POST /logout` clearing the cookie).
- [x] **Frontend Credentialed Client & Auth Context:** Added `User` interface and auth helpers (`frontend/src/lib/auth.ts`), credentialed `apiFetch` client (`frontend/src/lib/api.ts`) using `NEXT_PUBLIC_API_URL` and `credentials: "include"`, `AuthProvider`/`useAuth` context (`frontend/src/context/AuthContext.tsx`) wrapped in `frontend/src/app/layout.tsx`, and updated all `/api/repos/*` & `/api/issues/*` calls in `frontend/src/app/dashboard/page.tsx` to use `apiFetch`.
- [x] **Frontend GitHub OAuth UI, Route Guard & PAT Removal:** Added `LandingAuthActions` (`frontend/src/components/LandingAuthActions.tsx`) on `frontend/src/app/page.tsx`, added `useAuth` loading/unauthenticated route guard, profile header (`avatar_url` + `username`), client-state-clearing `Logout` handler, and removed the manual PAT input flow in `frontend/src/app/dashboard/page.tsx` (plus `useSyncExternalStore` hydration guard in `frontend/src/app/ThemeToggle.tsx`).
- [x] **Frontend Verification, Lint & Production Build:** Verified `npm run lint` (0 errors, 0 warnings), `npx tsc --noEmit` (0 errors), `npm run build` (5/5 static pages built cleanly), and full `frontend/src` security audit (all API calls via credentialed `apiFetch`, zero `any`/`eslint-disable`/`dangerouslySetInnerHTML`/`eval`/`localStorage`/`sessionStorage`/manual PAT remnants).
- [x] **Docker Compose & Env Wiring:** Forwarded `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_OAUTH_REDIRECT_URI`, `FRONTEND_URL`, `SESSION_JWT_SECRET`, `SESSION_JWT_EXPIRE_HOURS`, and `TOKEN_ENCRYPTION_KEY` to `backend` and passed `NEXT_PUBLIC_API_URL` via `frontend.build.args` in `docker-compose.yml` (with placeholders documented in `.env.example`).
- [x] **Database Schema Sync (`repositories.owner_user_id`):** Added idempotent schema sync in `backend/app/database.py` (`create_db_and_tables`) and applied `owner_user_id` (`UUID NOT NULL REFERENCES users(id)`) plus `ix_repositories_owner_user_id` to the live PostgreSQL `repositories` table.
- [x] **Backend OAuth Session Scoping & PAT Removal:** Added `get_current_user` (`issuepilot_session` cookie -> `verify_session_jwt` -> `User`) in `backend/app/security.py` (reused in `auth.py`, `repos.py`, `issues.py`), removed `pat` from `ConnectRepoRequest` (`repos.py`), scoped all repository/issue reads, deletes, and manual triage triggers strictly to `Repository.owner_user_id == current_user.id` (`404` / `403` on cross-user access), and updated `sync_repository_issues` (`services/sync.py`) to decrypt the owner's stored OAuth token inside an isolated `Session(engine)`.
- [x] **Pure Async Groq Triage Workflow (`openai/gpt-oss-120b`):** Replaced Google ADK / Gemini pipeline (`agent/agent.py`, `nodes.py`, `tools.py`, `services/triage.py`, removed `agent_runtime_app.py` and `google-adk`/`google-genai` dependencies from `pyproject.toml`/`uv.lock`) with concurrent `asyncio.gather()` execution via `GroqClient`, XML prompt-injection delimiters, degraded per-branch fault tolerance, and owner-decrypted GitHub OAuth token resolution for duplicate issue search.
- [x] **Good First Issue Finder — Deterministic Scanner & Cache:** Added `GoodFirstIssueScanRequest`, `CandidateGoodFirstIssue`, and `GoodFirstIssueItem` schemas (`backend/app/schemas/good_first_issue.py`), deterministic candidate filtering (`filter_candidate_issues`, excluding PRs, assigned, locked, and `comments > 10` threads while labeling and sorting starter issues first) and graceful Redis candidate caching (`gfi:candidates:{owner}:{name}`, 45-min TTL) in `backend/app/services/good_first_issue.py`, with unit tests in `backend/tests/unit/test_good_first_issue_scanner.py`.

- [x] **Good First Issue Finder — Groq Evaluator & API Routes:** Added batched single-call Groq evaluator `evaluate_good_first_issues` (`backend/app/agent/good_first_issue.py`, shortlist capped at 20, XML `<untrusted_issue_title>`/`<untrusted_issue_body>` delimiters, filtering `Too Complex`, descending `beginner_score` sort, graceful fallback on Groq errors), evaluated Redis caching (`gfi:evaluated:{owner}:{name}` / per-user scope for private repos in `backend/app/services/good_first_issue.py`), and `backend/app/routers/good_first_issues.py` mounted under `/api/good-first-issues` (`POST /scan` with cookie auth + rate limit + repo access check; `GET /curated`) in `backend/app/main.py`.

- [x] **Good First Issue Finder — Frontend `/explore` UI:** Added strict TypeScript types (`frontend/src/types/goodFirstIssue.ts`), credentialed API client (`frontend/src/lib/goodFirstIssues.ts`), auth-gated `/explore` page (`frontend/src/app/explore/page.tsx`) with repo scanner form, curated starter repos grid, and ranked issue cards (`beginner_score`, `category`, `is_labeled_gfi` badge, rationale, warning, safe GitHub link), plus **Explore GFI** / **Dashboard** navigation links in `dashboard/page.tsx` and `explore/page.tsx`.

- [x] **High-Severity Security Audit Remediations:** Hardened `get_client_ip()` against spoofable `X-Forwarded-For[0]` headers (`TRUST_PROXY_HEADERS` / rightmost hop parsing via `ipaddress`), added bounded thread-safe in-memory fallback throttling in `enforce_rate_limit()` when Redis is unavailable (`backend/app/security.py`), aligned `_is_cookie_secure()` and `validate_oauth_settings()` on `settings.IS_PRODUCTION` with configurable `COOKIE_SAMESITE` (`config.py`, `routers/auth.py`), added `/api/:path*` same-site rewrite proxy in `frontend/next.config.ts`, and neutralized XML delimiter/attribute breakout via `escape_untrusted_xml()` across `nodes.py` and `agent/good_first_issue.py` (verified in `backend/tests/unit/test_security_hardening.py`).

- [x] **Medium-Severity Security Audit Remediations:** Verified GitHub webhook HMAC-SHA256 signatures strictly before JSON decoding or DB lookups (`webhooks.py`) and generated per-repo `webhook_secret` via `secrets.token_hex(32)` (`repos.py`); narrowed OAuth scope to `read:user public_repo`, shortened default `SESSION_JWT_EXPIRE_HOURS` to `24`, and added Redis `jti` JWT revocation on `/api/auth/logout` (`auth.py`, `security.py`, `config.py`); removed silent `settings.GITHUB_PAT` fallback in `GitHubClient` (`github.py`, `tools.py`, `triage.py`); truncated triage `issue_body` (`_MAX_ISSUE_BODY_CHARS=5000` in `nodes.py`), capped initial sync triage fan-out (`_MAX_TRIAGE_ISSUES_PER_SYNC=15` in `sync.py`), and sanitized triage failure logging (`triage.py`); rejected `.`/`..` segments in `ConnectRepoRequest`, URL-encoded `github.py` paths, restricted GitHub avatar hosts (`isTrustedGitHubAvatarUrl`), and added `Content-Security-Policy` headers in `frontend/next.config.ts`.

- [x] **Low-Severity Security Audit & Cleanup Remediations:** Sanitized `ValueError` HTTP `400` responses (`repos.py`, `good_first_issues.py`), added `enforce_rate_limit()` coverage across read endpoints (`/api/auth/me`, `/api/repos`, `/api/issues`, `/api/issues/{id}`, `/api/issues/{id}/status`, `/api/good-first-issues/curated`), avoided extra GitHub metadata calls on cached `/api/good-first-issues/scan` hits via `get_cached_good_first_issues`, rejected malformed/negative `Content-Length` headers with `400` in `MaxBodySizeMiddleware` (`main.py`), removed dead `require_api_auth` (`security.py`), and removed unused `GITHUB_PAT`/`GEMINI_API_KEY`/`API_ACCESS_KEY` forwards from `docker-compose.yml`.

### Pending / Not Yet Implemented
- [ ] **Good First Issue Finder — Client-Side Category Filtering & Polish:** Interactive category filter pills and UI refinements on `/explore` remain pending.
- [ ] **Expanded Automated Tests:** Continue expanding unit/API/security regression tests beyond `test_good_first_issue_scanner.py` and `test_good_first_issue_evaluator.py`.

---

## 4. Critical System Parameters & Environment Notes
*(Names only — never store or log secret values in docs or code.)*
- **Backend Env Vars (`backend/app/config.py`, `agent/agent.py`, `agent_runtime_app.py`):**
  - `DATABASE_URL` (PostgreSQL connection string; fail-fast error in production if missing or using placeholder passwords)
  - `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` (parameterized in `docker-compose.yml`)
  - `ENVIRONMENT` (`development` by default; `production`/`prod` or Render `RENDER` enables production checks) and `SQL_ECHO` (`false` by default)
  - `REDIS_URL` (Redis connection string)
  - `GITHUB_PAT` (GitHub Personal Access Token; also accepted per-request in `/api/repos/connect`)
  - `GROQ_API_KEY`, `GROQ_MODEL` (default `"openai/gpt-oss-120b"`; `GEMINI_API_KEY` / `GOOGLE_API_KEY` remain optional and are no longer required at boot)
  - `API_ACCESS_KEY` (required for `/api/repos` and `/api/issues` via `Authorization: Bearer <token>` or `X-API-Key`; fails closed with `503` if unset)
  - `GITHUB_WEBHOOK_SECRET` (fallback HMAC-SHA256 secret when `Repository.webhook_secret` is unset; fails closed with `403` if neither is set)
  - `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_OAUTH_REDIRECT_URI`, `FRONTEND_URL`, `SESSION_JWT_SECRET`, `SESSION_JWT_EXPIRE_HOURS` (`24`), `TOKEN_ENCRYPTION_KEY` (GitHub OAuth & token/session crypto vars in `backend/app/config.py` and `backend/.env.example`; fail-fast error in production when required OAuth vars are missing/empty)
  - `ALLOWED_ORIGINS` (comma-separated explicit origins; defaults to `http://localhost:3000,https://issue-pilot-psi.vercel.app`)
  - Optional tuning vars: `MAX_REQUEST_BODY_BYTES` (`1048576`), `RATE_LIMIT_WINDOW_SECONDS` (`60`), `RATE_LIMIT_CONNECT_MAX` (`10`), `RATE_LIMIT_WEBHOOK_MAX` (`60`), `RATE_LIMIT_TRIAGE_MAX` (`20`), `RATE_LIMIT_GFI_SCAN_MAX` (`10`), `TRUST_PROXY_HEADERS`, `TRUSTED_PROXY_HOPS` (`1`), `COOKIE_SAMESITE` (`lax`; forces `Secure=True` if set to `none`)
  - Optional GCP/Vertex vars: `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` (set to `"global"` in Vertex fallback), `LOGS_BUCKET_NAME`
- **Key Precedence Rule (`backend/app/config.py`, `backend/app/agent/agent.py`):**
  - `GEMINI_API_KEY` takes explicit precedence over `GOOGLE_API_KEY` (with a warning logged without secrets if both differ); either sets `GOOGLE_GENAI_USE_VERTEXAI="False"`.
  - Only if both `GEMINI_API_KEY` and `GOOGLE_API_KEY` are unset does `agent.py` attempt `google.auth.default()` for Vertex AI ADC (`GOOGLE_CLOUD_LOCATION="global"`, `GOOGLE_GENAI_USE_VERTEXAI="True"`). On boot in production (`IS_PRODUCTION`), missing AI provider credentials raise `RuntimeError`.
- **Frontend Env Var (`frontend/src/lib/api.ts`, `frontend/Dockerfile`):**
  - `NEXT_PUBLIC_API_URL` (compiled at build time; defaults locally to `http://localhost:8000` with no hardcoded production URLs).
- **Mandatory Production Constraints:**
  - Use `fastapi.encoders.jsonable_encoder` inside manual `JSONResponse` calls containing SQLModel/UUID/datetime objects (`routers/issues.py`).
  - Keep `Cache-Control: no-store` on issue read endpoints so polling sees updated `priority` and `triaged_at` fields immediately.
  - Keep isolated `with Session(engine)` DB sessions and unique `InMemoryRunner` session/user IDs in background triage tasks (`services/triage.py`).
  - Restrict CORS `allow_origins` to explicit frontend origins via `ALLOWED_ORIGINS` in `backend/app/main.py` (never use `*` with `allow_credentials=True`).
  - Pair the Vercel frontend with `API_ACCESS_KEY` (via a server-side proxy/session flow) before turning on strict enforcement against live UI traffic.

---

## 5. Known Issues, Constraints & Next Steps
- **Known Gaps:** `backend/tests/unit/test_dummy.py` is still a placeholder; legacy `backend/tests/integration/test_agent*.py` still reference removed Google ADK classes; all High, Medium, and Low security audit remediations are complete.
- **Quota & Cost Constraints:** Groq API calls (`openai/gpt-oss-120b`) are subject to rate limits (`429`) and timeouts (handled via bounded backoff and sanitized status tracking in `GroqClient` / `triage.py`); `tools.py` truncates GitHub search issue snippets to 300 chars (`body_snippet[:300]`).
- **Active Endpoints:** `/api/auth/*` (`github/login`, `github/callback`, `me`, `logout`), `/api/repos/*`, `/api/issues/*`, `/api/webhooks/github`, `/api/good-first-issues/*` (`scan`, `curated`).
- **Prioritized Next Steps:**
  1. Replace `test_dummy.py` with comprehensive unit/security tests (and pass `--build-arg NEXT_PUBLIC_API_URL=...` for Docker frontend builds).
  2. Wire same-site proxy or `SameSite=None; Secure` for cross-origin production cookies.

---

## 6. Agent Orientation & Maintenance Rule
- **Read Order:** Every new AI agent session must read `PROJECT_STATE.md` first for rapid orientation, then follow `AGENTS.md` to read `skills/project-standards.md` and all task-relevant files in `skills/` before editing code or running commands.
- **Maintenance:** Update `PROJECT_STATE.md` whenever a milestone is completed, an architectural boundary or environment variable changes, a production deployment fix lands, or a known gap is resolved. Keep entries factual and concise—do not log speculative claims or secrets.
