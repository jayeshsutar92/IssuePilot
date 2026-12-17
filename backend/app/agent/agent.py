import logging
import os

import google.auth
from google.adk.apps import App
from google.adk.workflow import Workflow

from app.config import resolve_ai_provider_mode, settings

logger = logging.getLogger(__name__)


def configure_ai_provider(fail_on_missing: bool = False) -> str:
    """Configure Gemini API / Vertex AI provider with explicit precedence and safe logging."""
    gemini_key = settings.GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY", "").strip()
    google_key = settings.GOOGLE_API_KEY or os.environ.get("GOOGLE_API_KEY", "").strip()
    mode, resolved_key = resolve_ai_provider_mode(gemini_key, google_key)

    if mode in {"GEMINI_API_KEY", "GOOGLE_API_KEY"}:
        os.environ["GOOGLE_API_KEY"] = resolved_key
        os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "False"
        logger.info("AI provider configured via %s", mode)
        return mode

    try:
        _, project_id = google.auth.default()
        if project_id:
            os.environ["GOOGLE_CLOUD_PROJECT"] = project_id
            os.environ["GOOGLE_CLOUD_LOCATION"] = "global"
            os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "True"
            logger.info("AI provider configured via VERTEX_AI_ADC")
            return "VERTEX_AI_ADC"
    except Exception:
        pass

    message = (
        "No valid AI provider configured: set GEMINI_API_KEY, GOOGLE_API_KEY, "
        "or Google Cloud Vertex AI ADC."
    )
    if fail_on_missing:
        logger.error(message)
        raise RuntimeError(message)
    logger.warning(message)
    return "NONE"


configure_ai_provider(fail_on_missing=False)

from app.agent.nodes import (  # noqa: E402
    duplicate_detector,
    format_triage_summary,
    initialize_state,
    label_priority_predictor,
    merge_analysis,
    missing_info_checker,
)
from app.agent.schemas import IssueTriageResult  # noqa: E402

# Define workflow edges
edges = [
    ("START", initialize_state),
    (initialize_state, (duplicate_detector, missing_info_checker, label_priority_predictor)),
    ((duplicate_detector, missing_info_checker, label_priority_predictor), merge_analysis),
    (merge_analysis, format_triage_summary),
]

# Create the Issue Triage Workflow Agent
root_agent = Workflow(
    name="issue_triage_workflow",
    edges=edges,
    description="Analyzes GitHub issues for priority, duplicates, and missing information.",
    output_schema=IssueTriageResult,
)

# Export the app container
app = App(
    root_agent=root_agent,
    name="app",  # Must match directory name 'app' for evaluation consistency
)
