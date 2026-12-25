# Skill: AI Agents and ADK

## Purpose
Govern IssuePilot's Google Agent Development Kit (ADK) multi-agent workflow, Gemini 2.5 Flash configuration, session isolation, structured schemas, and anti-hallucination safeguards.

## Scope
Applies to `backend/app/agent/**` (`agent.py`, `nodes.py`, `schemas.py`, `tools.py`), `backend/app/agent_runtime_app.py`, `backend/app/services/triage.py`, and `backend/tests/eval/**`. Inherits `skills/project-standards.md` and `skills/security.md`.

## Mandatory Rules
1. **Model Preservation (`backend/GEMINI.md`):**
   - Keep `model="gemini-2.5-flash"` across `duplicate_detector`, `missing_info_checker`, and `label_priority_predictor` unless the user explicitly asks to change it.
   - Support both AI Studio (`GEMINI_API_KEY` -> `GOOGLE_API_KEY`, `GOOGLE_GENAI_USE_VERTEXAI="False"`) and Vertex AI ADC (`GOOGLE_CLOUD_LOCATION="global"`, `GOOGLE_GENAI_USE_VERTEXAI="True"`). On model 404 errors, check `GOOGLE_CLOUD_LOCATION` before touching model names.
2. **DAG Topology & Parallel Execution (`agent.py`):**
   - Preserve the parallel fan-out/fan-in graph: `START -> initialize_state -> (duplicate_detector, missing_info_checker, label_priority_predictor) -> merge_analysis (JoinNode) -> format_triage_summary`.
   - Keep `App(..., name="app")` aligned with the `app/` package directory for ADK evaluation compatibility.
3. **Unique Workflow Session IDs & Context Isolation (`triage.py`):**
   - Every invocation of `run_issue_triage` MUST create a fresh session with a unique `user_id` (`f"issue_{issue_number}_{uuid.uuid4().hex[:6]}"`) in `InMemoryRunner` so issue state never bleeds between concurrent or sequential triage runs.
4. **Structured Outputs & Enum Validation (`schemas.py`, `nodes.py`):**
   - Keep explicit `output_schema` (`DuplicateCheckResult`, `MissingInfoResult`, `LabelPriorityResult`, `IssueTriageResult`) on every `LlmAgent` and the root `Workflow`.
   - Safely coerce `priority` with `PriorityEnum(priority_str)` defaulting to `PriorityEnum.LOW` on invalid values.
5. **Grounded Tool Use & Token Discipline (`tools.py`):**
   - `github_search_issues` must truncate `body_snippet` (`[:300]`) to bound context size.
   - When `GITHUB_PAT` is absent, return deterministic mock data only as implemented for offline evaluation stability; never claim live GitHub results when running offline.
6. **Failure Handling & Anti-Hallucination:**
   - Wrap ADK runner execution in `try ... except` with `logger.error(..., exc_info=True)` (`triage.py`) so quota, rate-limit (429), or invalid API key errors fail safely without crashing FastAPI.
   - Never fabricate duplicate issue numbers, missing fields, or citations not supported by the issue text or `github_search_issues` tool output.

## Workflow
1. Read `skills/project-standards.md` and `backend/GEMINI.md`.
2. Inspect `agent.py`, `nodes.py`, `schemas.py`, and `tools.py` before modifying prompts, edges, or schemas.
3. Keep tool imports direct (e.g., `from app.agent.tools import github_search_issues`).
4. Validate changes with `uv run pytest tests/unit tests/integration` and, when agent behavior changes, `agents-cli eval run --dataset tests/eval/datasets/issues_eval.json`.

## Completion Checklist
- [ ] `gemini-2.5-flash` and `App(name="app")` remain intact unless explicitly requested otherwise.
- [ ] Per-run unique `user_id` and session isolation are preserved in `triage.py`.
- [ ] Every agent node enforces a Pydantic `output_schema`.
- [ ] Tool outputs remain token-bounded and handle missing PAT / API errors gracefully.
- [ ] No hallucinated duplicates or unsupported claims are introduced in prompts or outputs.
