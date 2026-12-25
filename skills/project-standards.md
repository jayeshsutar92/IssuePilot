# Skill: Project Standards

## Purpose
Define IssuePilot's core architecture boundaries, coding conventions, maintainability standards, and non-negotiable engineering rules across the entire repository.

## Scope
Applies to every task in `d:\Personal Project\Kaggle-Project`, across `frontend/`, `backend/`, `docker-compose.yml`, tests, and documentation. All other skills in `skills/` inherit these rules.

## Mandatory Rules
1. **Inspect Before Editing:** Read the exact target files and callers before proposing or writing changes. Never guess symbol names, schemas, or API payloads.
2. **Minimal, Scoped Diffs:** Change only what the task requires. Preserve unrelated code, comments, docstrings, UI copy, routing, and database schemas unless explicitly asked to modify them.
3. **Strict Layer Separation:**
   - `frontend/src/app/`: UI rendering, client state, and HTTP calls to `API_HOST`.
   - `backend/app/routers/`: HTTP request/response handling, query filtering, status codes, and `BackgroundTasks` dispatch only.
   - `backend/app/services/`: External integrations (`github.py`), sync orchestration (`sync.py`), and background triage execution (`triage.py`).
   - `backend/app/agent/`: Google ADK workflow graph (`agent.py`), nodes (`nodes.py`), Pydantic output schemas (`schemas.py`), and ADK tools (`tools.py`).
   - `backend/app/models.py` & `database.py`: SQLModel tables and engine/session management.
4. **No Hallucinated Features or Claims:** Never claim a file, endpoint, env var, test result, or architectural behavior exists unless directly observed in this repository or tool output.
5. **Preserve Existing Scoped Rules:** Respect `backend/GEMINI.md` (e.g., never swap the AI model unless asked) and `frontend/AGENTS.md` (check `frontend/node_modules/next/dist/docs/` before relying on Next.js 16 APIs).
6. **Production Parity:** Every change must work both locally (`docker compose up` or manual dev servers) and in the live split deployment (Vercel frontend + Render backend).

## Workflow
1. Read `AGENTS.md` and this skill at the start of every task.
2. Identify and read all domain-specific skills in `skills/` relevant to the files you will touch.
3. Plan the smallest change that solves the root cause without violating layer boundaries.
4. Implement the change cleanly without duplicating logic or leaving dead imports/code.
5. Run the verification checks required by `skills/testing-and-verification.md` and domain skills.

## Completion Checklist
- [ ] Target files were read before editing.
- [ ] Changes stay strictly within the requested scope and layer boundaries.
- [ ] No unrelated code, comments, schemas, or models were altered.
- [ ] Local and production environment behavior (Vercel/Render/Docker) was considered.
- [ ] All relevant domain skills and verification checks passed honestly.
