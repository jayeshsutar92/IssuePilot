# IssuePilot

**Autonomous GitHub issue triage powered by a parallel multi-agent workflow.**  
Built with FastAPI, Next.js, PostgreSQL, Google ADK, and Gemini 2.5 Flash to turn raw incoming GitHub issues into prioritized, deduplicated, maintainer-ready triage cards.

- **Live Frontend (Vercel):** https://issue-pilot-psi.vercel.app
- **Live Backend (Render):** https://issuepilot.onrender.com

---

## 1. The "Why"

Open-source maintainers spend disproportionate engineering time on repetitive first-pass triage rather than shipping fixes:
- **Duplicate noise:** Users file bug reports without searching closed or open issues first.
- **Incomplete bug reports:** Vague tickets ("it crashed on my machine") stall back-and-forth without logs, reproduction steps, or environment context.
- **Slow severity routing:** Critical regressions sit unsorted alongside typos and minor feature requests.

IssuePilot automates that first-pass triage loop—both on initial repository sync and in real time via GitHub webhooks—so maintainers open a pre-analyzed queue with severity tiers, duplicate references, missing-context flags, and a draft reply ready to review.

---

## 2. Requirements Gathering

Requirements were scoped directly from the day-to-day maintainer triage workflow and the evaluation criteria of the **Google × Kaggle AI Agents** capstone rather than fabricated user surveys:
- **Core Capabilities Required:** Repository onboarding via GitHub PAT, automatic historical issue sync, live GitHub `issues` webhook ingestion (`opened` / `edited`), structured triage output (`priority`, `is_duplicate`, `missing_information`, `suggested_labels`, `rationale`, `suggested_maintainer_response`), and a filterable maintainer dashboard.
- **Operational Constraints:** Sub-second HTTP endpoints (heavy LLM/GitHub work offloaded asynchronously), deterministic JSON outputs safe for relational storage, and offline-capable evaluation datasets so agent quality could be regression-tested without hitting rate limits.

---

## 3. Approach & Architectural Decisions

### Core Stack
| Layer | Choice | Role in IssuePilot |
| :--- | :--- | :--- |
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4 | Landing page (`/`) and interactive triage dashboard (`/dashboard`) with `next-themes` light/dark support |
| **Backend** | FastAPI, SQLModel / SQLAlchemy, HTTPX | Async REST API (`/api/repos`, `/api/issues`, `/api/webhooks`), background task dispatch, GitHub REST integration |
| **Database & Infra** | PostgreSQL 15, Redis 7, Docker Compose | Relational persistence (`repositories`, `issue_triages`), containerized local stack (`REDIS_URL` provisioned for caching/extension) |
| **AI Orchestration** | Google ADK (`Workflow`, `LlmAgent`, `JoinNode`), Gemini 2.5 Flash | Parallel DAG workflow with Pydantic output schemas (`DuplicateCheckResult`, `MissingInfoResult`, `LabelPriorityResult`, `IssueTriageResult`) |

### Multi-Agent Execution Flow
```text
START ─▶ initialize_state ─┬─▶ duplicate_detector (tool: github_search_issues) ─┬─▶ merge_analysis ─▶ format_triage_summary
                           ├─▶ missing_info_checker                              │
                           └─▶ label_priority_predictor                          │
```

### Key Technical Decisions & Trade-Offs
- **Parallel DAG vs. Monolithic Prompt (`backend/app/agent/agent.py`, `nodes.py`):** Splitting triage into three concurrent `LlmAgent` nodes joined by `JoinNode` reduces latency and prevents tool-calling overhead from degrading priority/label classification. Trade-off: slightly higher orchestration boilerplate in `format_triage_summary` to merge outputs cleanly.
- **Strict Pydantic Schemas (`backend/app/agent/schemas.py`):** Every agent node outputs a validated Pydantic model (`PriorityEnum`, structured lists, rationale). Trade-off: slightly stricter prompt constraints in exchange for zero unparseable JSON in PostgreSQL.
- **FastAPI `BackgroundTasks` vs. Separate Worker Queue (`backend/app/routers/issues.py`, `webhooks.py`):** Using FastAPI's built-in `BackgroundTasks` kept deployment lean for single-container hosting (Render + Docker Compose) while avoiding blocking HTTP responses during LLM calls. Trade-off: long-running triage tasks share the API process lifecycle; Redis (`redis:7-alpine`) is provisioned in `docker-compose.yml` and `backend/app/config.py` (`REDIS_URL`) as the natural upgrade path for distributed workers or response caching.
- **Token-Truncated Tool Grounding (`backend/app/agent/tools.py`):** `github_search_issues` truncates issue bodies to 300 characters (`body_snippet`) and falls back to deterministic mock results when `GITHUB_PAT` is absent, keeping token usage predictable and local ADK evaluations reproducible.
- **Direct Client-Side Polling vs. WebSockets (`frontend/src/app/dashboard/page.tsx`):** Manual triage triggers poll with a short timeout and `Cache-Control: no-store` backend headers rather than maintaining persistent WebSocket connections, minimizing deployment complexity across Vercel and Render.

---

## 4. Challenges Solved

- **Background DB Session Isolation (`backend/app/services/triage.py`):** FastAPI request-scoped `Session` dependencies close as soon as an HTTP response returns, which breaks async `BackgroundTasks`. Resolved by opening an independent `with Session(engine) as db_session:` inside `run_issue_triage`.
- **Cross-Issue Context Bleeding in ADK (`backend/app/services/triage.py`):** Reusing session identifiers inside `InMemoryRunner` risked leaking prior issue state across triage runs. Resolved by generating an isolated per-run user/session key (`f"issue_{issue_number}_{uuid.uuid4().hex[:6]}"`) for every execution.
- **UUID JSON Serialization Crash in Production (`backend/app/routers/issues.py`):** Returning raw SQLModel `.dict()` payloads inside `JSONResponse` triggered `TypeError: Object of type UUID is not JSON serializable` on `/api/issues`. Resolved by wrapping serialized payloads with FastAPI's `jsonable_encoder(...)` while keeping `Cache-Control: no-store` headers intact.
- **Stale Cached Triage Responses & Missing Priority Badges (`backend/app/routers/issues.py`):** Browser/proxy caching caused freshly triaged issues to return `priority: null` on the live Vercel frontend. Resolved by enforcing `Cache-Control: no-store` on both `GET /api/issues` and `GET /api/issues/{issue_id}`.
- **Vercel-to-Render URL Resolution & CORS (`frontend/src/app/dashboard/page.tsx`, `backend/app/main.py`):** Production frontend builds fell back to `http://localhost:8000` when `NEXT_PUBLIC_API_URL` was unset. Resolved by adding a `NODE_ENV === "production"` fallback to `https://issuepilot.onrender.com` alongside FastAPI `CORSMiddleware`.
- **Hidden Non-ASCII Characters in GitHub PATs (`backend/app/services/github.py`):** Pasted tokens containing invisible Unicode characters caused cryptic `httpx` header encoding failures. Resolved by stripping and validating `.isascii()` in `GitHubClient.__init__` with an explicit `ValueError` message.

---

## 5. Feedback & Iteration Loop

Iteration was driven by structured ADK evaluations and end-to-end live deployment testing (Vercel + Render + real GitHub repositories):
1. **Automated Eval Harness (`backend/tests/eval/datasets/issues_eval.json`, `eval_config.yaml`):** Built repeatable test cases covering duplicate matching (`#105` vs `#42`), vague crash reports lacking diagnostic context (`#106`), and well-formed critical security bugs (`#107`), scored by an LLM-as-judge rubric.
2. **Production Serialization & Caching Fixes:** Live deployment testing surfaced the `UUID` serialization error, `JSONResponse` import omission, and stale browser cache behavior hiding priority badges—all fixed and verified against the deployed endpoints.
3. **Maintainer UX Refinements (`frontend/src/app/dashboard/page.tsx`):** Added a one-click **"Copy Summary"** button (formatted with priority, duplicate status, missing fields, reasoning, and maintainer draft response) plus dark/light theme toggling (`ThemeToggle.tsx`) to make the triage output immediately actionable inside GitHub.
4. **Prioritized Roadmap:** Next iterations focus on GitHub OAuth (replacing manual PAT entry), automated GitHub label/comment write-back, and moving background triage jobs onto a dedicated Redis-backed worker queue.

---

## Quick Setup

### Option A: Docker Compose (Recommended)
Create a root `.env` file with `GITHUB_PAT=...` and `GEMINI_API_KEY=...`, then run:
```bash
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend API & Swagger Docs: `http://localhost:8000/docs`

### Option B: Local Manual Setup
1. **Start PostgreSQL & Redis:**
   ```bash
   docker compose up -d db redis
   ```
2. **Run Backend (`backend/`):**
   ```bash
   cd backend
   uv sync --all-extras
   uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```
3. **Run Frontend (`frontend/`):**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
4. **Run Agent Evaluation (`backend/`):**
   ```bash
   agents-cli eval run --dataset tests/eval/datasets/issues_eval.json
   ```

---

## License
Apache-2.0
