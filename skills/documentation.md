# Skill: Documentation

## Purpose
Keep IssuePilot's `README.md`, API documentation, setup guides, environment variable docs, and architectural notes accurate, concise, and strictly grounded in the codebase.

## Scope
Applies to `README.md`, `architecture.txt`, `.env.example`, docstrings, and FastAPI OpenAPI metadata. Inherits `skills/project-standards.md`.

## Mandatory Rules
1. **Truthful, Code-Grounded Claims:** Every documented endpoint, file path, environment variable, stack component, and behavior MUST match the actual repository files. Never invent metrics, user interviews, or unimplemented features.
2. **Respect Project Scope:** Keep documentation strictly focused on IssuePilot. Never reference unrelated projects or fabricate demo sections when omitted by the user.
3. **Environment Variable Documentation:** Document only real variables read by the project:
   - Backend (`backend/app/config.py` / `docker-compose.yml`): `DATABASE_URL`, `REDIS_URL`, `GITHUB_PAT`, `GEMINI_API_KEY` (and optional GCP/ADK vars in `agent.py` / `agent_runtime_app.py`: `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, `LOGS_BUCKET_NAME`).
   - Frontend (`frontend/src/app/dashboard/page.tsx`): `NEXT_PUBLIC_API_URL`.
4. **API & Setup Accuracy:**
   - Document verified endpoints (`/api/repos`, `/api/repos/connect`, `/api/repos/{repo_id}`, `/api/issues`, `/api/issues/{issue_id}`, `/api/issues/{issue_id}/triage`, `/api/webhooks/github`) and FastAPI Swagger docs (`/docs`).
   - Keep Docker Compose (`docker compose up --build`) and manual local setup commands (`uv sync --all-extras`, `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`, `npm install`, `npm run dev`, `agents-cli eval run --dataset tests/eval/datasets/issues_eval.json`) exact and working.
5. **Decision & Architecture Recording:** When recording architectural decisions or trade-offs (e.g., in `README.md` or `architecture.txt`), clearly explain *why* the choice was made, what trade-off exists, and which files implement it.
6. **Commit Boundaries:** Do not commit local scratch/reference docs (such as `architecture.txt` or `explained.txt`) unless explicitly instructed by the user.

## Workflow
1. Read `skills/project-standards.md` and inspect the relevant source files before updating docs.
2. Verify every path, command, URL, and env var against the current repository.
3. Write clear, scannable Markdown without filler or outdated placeholders (e.g., avoid broken image links).

## Completion Checklist
- [ ] All file paths, symbols, commands, and env vars match the current repository.
- [ ] No fabricated claims, user metrics, or unrelated project references exist.
- [ ] Architectural decisions clearly state rationale and trade-offs.
- [ ] Uncommitted local docs (`architecture.txt`) remain untracked unless requested otherwise.
