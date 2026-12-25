# Skill: Backend Development

## Purpose
Enforce safe, production-ready FastAPI, SQLModel/SQLAlchemy, PostgreSQL, Redis, async HTTP, and JSON serialization practices across `backend/`.

## Scope
Applies to `backend/app/**` (`main.py`, `config.py`, `database.py`, `models.py`, `routers/`, `services/`) and backend runtime configuration. Inherits `skills/project-standards.md`.

## Mandatory Rules
1. **Isolated Database Sessions in Background Tasks:** Never pass a request-scoped `Depends(get_session)` SQLModel `Session` into `BackgroundTasks`. Background functions (`run_issue_triage`, and any new background worker) MUST open and manage their own independent `with Session(engine) as db_session:` block.
   - *Known technical debt to avoid copying:* `backend/app/routers/repos.py` currently passes `db` to `sync_repository_issues`; do not repeat this pattern and fix it if touching sync lifecycle.
2. **Safe JSON Serialization (`jsonable_encoder`):** Whenever returning SQLModel/Pydantic models or ORM rows inside `JSONResponse(...)`, always wrap the payload in `from fastapi.encoders import jsonable_encoder` (e.g., `JSONResponse(content=jsonable_encoder(...), ...)`). Never manually stringify `UUID` or `datetime` fields or return raw `.dict()` directly into `JSONResponse`, which causes `TypeError: Object of type UUID is not JSON serializable`.
3. **Cache-Control for Mutable Triage Reads:** Keep `headers={"Cache-Control": "no-store"}` (via `JSONResponse` or `Response`) on `GET /api/issues` and `GET /api/issues/{issue_id}` so browsers/CDNs never cache `priority: null` during background triage updates.
4. **Input & Output Validation:** Use Pydantic schemas (`ConnectRepoRequest`, `RepoResponse`, `IssueTriage`) for request bodies and `response_model` contracts. Validate missing/malformed inputs with explicit `HTTPException` status codes (e.g., `400`, `404`).
5. **Async Hygiene & External Clients:** Use `httpx.AsyncClient` with explicit timeouts and `try ... finally: await client.close()` (as in `GitHubClient`). Never leak open HTTP clients.
6. **PostgreSQL & Redis Alignment:** Keep SQLModel table schemas in `backend/app/models.py` (`repositories`, `issue_triages`) intact unless a schema change is explicitly requested. `REDIS_URL` is configured in `app/config.py` and provisioned in `docker-compose.yml`—use it intentionally if adding caching or worker queues, without breaking startup when Redis is absent unless required.
7. **Startup & Import Integrity:** Verify all FastAPI/Starlette/SQLModel imports (`Response`, `JSONResponse`, `jsonable_encoder`) and test importing `app.main:app` after edits.

## Workflow
1. Read `skills/project-standards.md` and `backend/GEMINI.md`.
2. Inspect the target router/service and `backend/app/models.py`.
3. Ensure any background work creates its own DB session and handles exceptions cleanly without crashing the event loop.
4. Verify JSON responses serialize `UUID`, `datetime`, `Enum`, and `JSON` list columns cleanly.
5. Run syntax, import, lint, and unit/integration checks per `skills/testing-and-verification.md`.

## Completion Checklist
- [ ] All imports (`Response`, `JSONResponse`, `jsonable_encoder`, etc.) are present and verified.
- [ ] Background tasks do not reuse closed request-scoped `Session` objects.
- [ ] `JSONResponse` payloads pass through `jsonable_encoder`.
- [ ] `Cache-Control: no-store` is preserved on issue polling endpoints.
- [ ] External HTTP clients are closed in `finally` blocks and errors return clean `HTTPException`s.
