import json
import logging

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings
from app.database import create_db_and_tables
from app.routers import auth, good_first_issues, issues, repos, webhooks

logger = logging.getLogger(__name__)


class _PayloadTooLargeError(Exception):
    """Raised internally when a streamed request body exceeds MAX_REQUEST_BODY_BYTES."""


class MaxBodySizeMiddleware:
    """ASGI middleware enforcing a hard request body limit before JSON buffering."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def _send_error(self, send: Send, status_code: int, detail: str) -> None:
        body = json.dumps({"detail": detail}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        raw_length = headers.get(b"content-length")
        if raw_length is not None:
            try:
                length_text = raw_length.decode("ascii").strip()
            except UnicodeDecodeError:
                await self._send_error(
                    send,
                    status.HTTP_400_BAD_REQUEST,
                    "Invalid Content-Length header.",
                )
                return
            if not length_text.isdigit():
                await self._send_error(
                    send,
                    status.HTTP_400_BAD_REQUEST,
                    "Invalid Content-Length header.",
                )
                return
            if int(length_text) > self.max_bytes:
                await self._send_error(
                    send,
                    status.HTTP_413_CONTENT_TOO_LARGE,
                    "Payload Too Large",
                )
                return

        received_bytes = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_bytes:
                    raise _PayloadTooLargeError()
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except _PayloadTooLargeError:
            if not response_started:
                await self._send_error(
                    send,
                    status.HTTP_413_CONTENT_TOO_LARGE,
                    "Payload Too Large",
                )


# Initialize FastAPI App
app = FastAPI(
    title="IssuePilot API",
    description="Backend API for IssuePilot - AI-powered GitHub Issue Triage Platform",
    version="1.0.0",
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Log unhandled errors server-side and return a standardized generic 500 JSON body."""
    logger.exception("Unhandled exception during %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error."},
    )


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    forwarded_proto = request.headers.get("x-forwarded-proto", "").lower()
    if request.url.scheme == "https" or forwarded_proto == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# Enforce request size limit before buffering/parsing JSON
app.add_middleware(MaxBodySizeMiddleware, max_bytes=settings.MAX_REQUEST_BODY_BYTES)

# Explicit CORS origins (outermost middleware so error responses also carry CORS headers)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-API-Key",
        "X-GitHub-Event",
        "X-Hub-Signature-256",
    ],
)


# Register database tables and validate boot config on startup
@app.on_event("startup")
def on_startup():
    create_db_and_tables()
    if settings.GROQ_API_KEY:
        logger.info("AI provider configured via GROQ_API_KEY (model=%s).", settings.GROQ_MODEL)
    else:
        logger.warning("GROQ_API_KEY is not configured; AI triage runs will fail until set.")


# Include Routers
app.include_router(auth.router)
app.include_router(good_first_issues.router)
app.include_router(repos.router)
app.include_router(issues.router)
app.include_router(webhooks.router)


@app.get("/")
def read_root():
    return {"message": "Welcome to IssuePilot API", "status": "running"}
