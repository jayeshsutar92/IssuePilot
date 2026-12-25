# Skill: Git and Dependencies

## Purpose
Ensure safe Git operations, clean Python (`uv`) and Node (`npm`) dependency management, lockfile integrity, and disciplined Docker configuration across IssuePilot.

## Scope
Applies to Git staging/commits/pushes, `backend/pyproject.toml`, `backend/uv.lock`, `frontend/package.json`, `frontend/package-lock.json`, `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, and `.gitignore`/`.ignore`. Inherits `skills/project-standards.md`.

## Mandatory Rules
1. **Safe, Explicit Git Operations:**
   - Inspect `git status` and `git diff` before staging.
   - Stage only explicit paths related to the task (e.g., `git add <file>`). Avoid `git add .` when untracked local files (such as `architecture.txt`, scratch notes, or local working-tree edits) exist.
   - Never commit `.env`, API keys, `.venv/`, `node_modules/`, `postgres_data/`, or `redis_data/`.
   - Ensure local Git commit author identity matches:
     - `user.name`: `Jay`
     - `user.email`: `jayeshsutar312@gmail.com`
   - Never force-push or rewrite shared history unless explicitly instructed.
2. **Python Dependency Discipline (`backend/`):**
   - Manage Python packages strictly with `uv` (`pyproject.toml` + `uv.lock`). Do not install ad-hoc global packages or edit `uv.lock` manually.
   - Run backend commands via `uv run ...` or `backend/.venv`. Do not introduce heavy dependencies when FastAPI/SQLModel/HTTPX/ADK already cover the need.
3. **Node Dependency Discipline (`frontend/`):**
   - Manage frontend packages with `npm` (`package.json` + `package-lock.json`). Do not add state libraries or UI kits unless explicitly justified and approved.
   - Keep `frontend/Dockerfile` and `frontend/package.json` scripts (`dev`, `build`, `start`, `lint`) consistent.
4. **Docker & Container Hygiene:**
   - Keep `docker-compose.yml` service names (`db`, `redis`, `backend`, `frontend`) and environment variable passthroughs (`DATABASE_URL`, `REDIS_URL`, `GITHUB_PAT`, `GEMINI_API_KEY`, `NEXT_PUBLIC_API_URL`) synchronized with `backend/app/config.py` and `frontend/src/app/dashboard/page.tsx`.
   - Note that `frontend/Dockerfile` sets `ENV NEXT_PUBLIC_API_URL=http://localhost:8000` for container builds; verify build-time env behavior for production targets (Vercel).
5. **Minimal Changes:** Keep dependency and container diffs strictly scoped to the task.

## Workflow
1. Read `skills/project-standards.md`.
2. Check `git status` before and after dependency or config edits.
3. If dependencies change, update lockfiles via the official tool (`uv sync` / `npm install`) and verify container/build compatibility.
4. Stage only intended files and write concise, descriptive commit messages.

## Completion Checklist
- [ ] `git status` reviewed; commit author (`Jay <jayeshsutar312@gmail.com>`) verified; no secrets or unintended untracked files staged.
- [ ] No unnecessary Python or npm dependencies introduced.
- [ ] Lockfiles (`uv.lock`, `package-lock.json`) remain consistent with manifests if dependencies changed.
- [ ] `docker-compose.yml` and Dockerfiles remain aligned with app configuration.
