import asyncio
import html
import json
import logging
import random
from typing import TypeVar

import groq
from groq import AsyncGroq
from pydantic import BaseModel, ValidationError

from app.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class GroqClientError(RuntimeError):
    """Sanitized error raised when Groq inference fails or returns invalid structured output."""


def escape_untrusted_xml(value: object) -> str:
    """Escape XML/HTML special characters (<, >, &, \", ') in untrusted content."""
    return html.escape(str(value), quote=True)


def _strip_json_fences(raw_text: str) -> str:
    """Strip optional markdown code fences around JSON output."""
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _extract_retry_after(exc: groq.APIStatusError) -> float | None:
    """Parse Retry-After header seconds if provided by Groq on 429/5xx responses."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    raw = headers.get("retry-after")
    if not raw:
        return None
    try:
        delay = float(raw)
        return max(0.0, min(delay, 30.0))
    except (TypeError, ValueError):
        return None


class GroqClient:
    """Async Groq SDK wrapper with bounded retries, timeouts, and strict Pydantic JSON parsing."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        base_backoff_seconds: float = 1.0,
    ) -> None:
        self.api_key = (api_key if api_key is not None else settings.GROQ_API_KEY).strip()
        self.model = (model if model is not None else settings.GROQ_MODEL).strip() or "openai/gpt-oss-120b"
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.base_backoff_seconds = base_backoff_seconds
        self._client: AsyncGroq | None = None

    def _get_client(self) -> AsyncGroq:
        if not self.api_key:
            raise GroqClientError("GROQ_API_KEY is not configured.")
        if self._client is None:
            # Disable SDK-level retries so our bounded exponential backoff handles retries once
            self._client = AsyncGroq(
                api_key=self.api_key,
                timeout=self.timeout_seconds,
                max_retries=0,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None

    async def __aenter__(self) -> "GroqClient":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    def _compute_backoff(self, attempt: int, exc: Exception) -> float:
        if isinstance(exc, groq.APIStatusError):
            retry_after = _extract_retry_after(exc)
            if retry_after is not None:
                return retry_after
        jitter = random.uniform(0.0, 0.25)
        return min(30.0, self.base_backoff_seconds * (2**attempt) + jitter)

    async def generate_structured_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        model: str | None = None,
        temperature: float = 0.1,
        max_tokens: int = 2048,
    ) -> T:
        """Call Groq chat completions with json_object mode and validate strictly against response_model."""
        client = self._get_client()
        target_model = (model or self.model).strip() or self.model
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                completion = await client.chat.completions.create(
                    model=target_model,
                    messages=messages,
                    response_format={"type": "json_object"},
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                raw_content = (
                    completion.choices[0].message.content
                    if completion.choices and completion.choices[0].message
                    else None
                )
                if not raw_content:
                    raise GroqClientError("Groq returned an empty completion payload.")

                cleaned = _strip_json_fences(raw_content)
                parsed = json.loads(cleaned)
                return response_model.model_validate(parsed)

            except (json.JSONDecodeError, ValidationError) as exc:
                logger.warning(
                    "Groq structured output validation failed for %s (%s).",
                    response_model.__name__,
                    type(exc).__name__,
                )
                raise GroqClientError(
                    f"Invalid structured JSON returned for {response_model.__name__}."
                ) from exc

            except (groq.RateLimitError, groq.APITimeoutError, groq.APIConnectionError, groq.InternalServerError) as exc:
                last_exc = exc
                status_code = getattr(exc, "status_code", None)
                logger.warning(
                    "Transient Groq API error on attempt %s/%s (%s, status=%s).",
                    attempt + 1,
                    self.max_retries + 1,
                    type(exc).__name__,
                    status_code,
                )
                if attempt < self.max_retries:
                    await asyncio.sleep(self._compute_backoff(attempt, exc))
                    continue
                raise GroqClientError(
                    "Groq inference failed due to transient rate-limit or network error."
                ) from exc

            except groq.APIStatusError as exc:
                status_code = getattr(exc, "status_code", None)
                if status_code in _RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                    last_exc = exc
                    logger.warning(
                        "Retryable Groq status %s on attempt %s/%s.",
                        status_code,
                        attempt + 1,
                        self.max_retries + 1,
                    )
                    await asyncio.sleep(self._compute_backoff(attempt, exc))
                    continue
                logger.error(
                    "Groq API rejected request (status=%s, type=%s).",
                    status_code,
                    type(exc).__name__,
                )
                raise GroqClientError(
                    f"Groq API request failed (status={status_code})."
                ) from exc

            except GroqClientError:
                raise

            except Exception as exc:
                logger.error("Unexpected Groq client error (%s).", type(exc).__name__)
                raise GroqClientError("Unexpected error during Groq inference.") from exc

        raise GroqClientError("Groq inference failed after retries.") from last_exc
