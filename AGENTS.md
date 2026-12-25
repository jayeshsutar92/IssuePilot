# IssuePilot Agent Instructions

This root `AGENTS.md` file is automatically loaded by the IDE across the entire IssuePilot repository as an always-active workspace rule.

## Mandatory Skill Loading Rule

**Before starting ANY task** (implementation, bug fix, debugging, refactoring, testing, or documentation):
1. Always read `skills/project-standards.md` first.
2. Consult the routing table below and read **every** skill in `skills/` relevant to your task before editing files or running commands.
3. Follow each consulted skill's mandatory rules throughout implementation, and verify its completion checklist before finishing.
4. Also follow existing scoped rules where applicable: `backend/GEMINI.md` and `frontend/AGENTS.md`.

## Skill Routing Table (`skills/`)

| Skill File | Consult When Working On |
| :--- | :--- |
| `skills/project-standards.md` | **Every task** (architecture boundaries, minimal diffs, production parity) |
| `skills/frontend-development.md` | `frontend/**` (Next.js 16, React 19, TypeScript, Tailwind CSS, ESLint, accessibility) |
| `skills/backend-development.md` | `backend/app/**` (FastAPI, SQLModel, PostgreSQL, Redis, background sessions, `jsonable_encoder`) |
| `skills/testing-and-verification.md` | Running tests, linting, ADK evals, verifying API responses, reporting results |
| `skills/security.md` | Env vars/secrets, PAT validation, GitHub webhooks, CORS, untrusted issue inputs |
| `skills/github-integration-and-triage.md` | GitHub REST client, repo connection/sync, webhook events, triage normalization |
| `skills/ai-agents-and-adk.md` | `backend/app/agent/**`, `agent_runtime_app.py`, `triage.py`, Gemini 2.5 Flash, ADK DAG |
| `skills/git-and-dependencies.md` | `git` staging/commits, `pyproject.toml`/`uv.lock`, `package.json`, Dockerfiles, `docker-compose.yml` |
| `skills/documentation.md` | `README.md`, `architecture.txt`, `.env.example`, API/setup docs |

## Activation & Discovery Note

- **Automatic Layer (`AGENTS.md`):** Antigravity IDE natively discovers and injects root `AGENTS.md` on every task in this repository.
- **On-Demand Layer (`skills/*.md`):** Flat Markdown files inside root `skills/` are **not** auto-injected into context by Antigravity's native skill loader (which discovers `.agents/skills/<name>/SKILL.md` or `.agents/skills.json` packages via progressive disclosure). Therefore, agents rely on this always-active `AGENTS.md` rule to read the required `skills/*.md` files at task start; users may also explicitly reference `@skills/<name>.md` in a prompt when they want a specific skill loaded immediately.
