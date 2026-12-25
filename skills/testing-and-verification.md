# Skill: Testing and Verification

## Purpose
Establish rigorous, truthful testing and verification procedures across IssuePilot's backend, frontend, ADK evaluation harness, and local-vs-production environments.

## Scope
Applies whenever validating changes, debugging issues, running `pytest`, `agents-cli eval`, linters, or reporting results to the user. Inherits `skills/project-standards.md`.

## Mandatory Rules
1. **Honest Reporting Only:** Report a test, lint, build, or import check as passing ONLY if you ran it after your final edit and observed every check pass without skipped or weakened assertions. State the exact command, scope, and any mocked/offline conditions.
2. **Never Invent User-Specific Parameters:** Do not fabricate GitHub repository names, PATs, user IDs, webhook payloads, or production database records when running tests. Use only explicitly provided inputs or the repository's existing test/eval fixtures (e.g., `tests/eval/datasets/issues_eval.json`, `github_search_issues` offline mock when `GITHUB_PAT` is unset).
3. **Verify Both Payload and Behavior (Local vs. Live):**
   - For API changes, verify actual serialized JSON structure (ensuring fields like `priority`, `id` UUIDs, `triaged_at`, `missing_information`, `suggested_labels`, and `Cache-Control: no-store` headers are present).
   - Explicitly distinguish local verification (`http://localhost:8000` / `http://localhost:3000`) from live deployment behavior (`https://issue-pilot-psi.vercel.app` / `https://issuepilot.onrender.com`).
   - Do not open or interact with a browser unless the task explicitly asks for browser verification.
4. **Backend Verification Commands (from `backend/`):**
   - Import & syntax smoke check: `uv run python -m compileall -q app/` and `uv run python -c "from app.main import app; print('OK')"`
   - Unit & integration tests: `uv run pytest tests/unit tests/integration`
   - Code quality: `uv run ruff check .`
   - ADK Agent evaluation (when changing `app/agent/`): `agents-cli eval run --dataset tests/eval/datasets/issues_eval.json` (or `agents-cli eval generate` / `grade` per `backend/GEMINI.md`)
5. **Frontend Verification Commands (from `frontend/`):**
   - Lint check (must be 0 errors/warnings on changed code): `npm run lint`
   - Type check / build check: `npx tsc --noEmit` and `npm run build` when production config/env resolution is touched.
6. **Stop on Repeated Failures:** Per `backend/GEMINI.md`, if the same error occurs 3+ times, diagnose the root cause instead of blindly retrying.

## Workflow
1. Identify which layers changed (`backend/`, `frontend/`, `agent/`, `docker-compose.yml`).
2. Run static/import/lint checks first, then unit/integration tests or ADK evaluations as applicable.
3. Inspect full command output and fix any regressions or warnings introduced by your change.
4. Report exact commands run and exact observed results.

## Completion Checklist
- [ ] Only existing fixtures or user-provided parameters were used (no fabricated data).
- [ ] Post-edit verification ran on every modified layer.
- [ ] Serialized JSON responses and headers were verified when APIs changed.
- [ ] Local vs. live production differences were checked if deployment/env/CORS logic changed.
- [ ] Final summary reports only directly observed commands and outcomes.
