"""The service logger, whose lines carry the caller's request ID (P4.7)."""

import logging
import re
from collections.abc import Awaitable, Callable
from contextvars import ContextVar

from fastapi import Request, Response

logger = logging.getLogger("uvicorn.error")

# The core sends the request ID of the upload or job that caused each call; it
# prefixes this service's log lines, so one ID traces a validation through both.
REQUEST_ID: ContextVar[str] = ContextVar("request_id", default="-")
SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = f"[{REQUEST_ID.get()}] {record.msg}"
        return True


logger.addFilter(_RequestIdFilter())


async def bind_request_id(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """HTTP middleware: log this request's lines under the caller's ID."""
    supplied = request.headers.get("x-request-id", "")
    token = REQUEST_ID.set(supplied if SAFE_REQUEST_ID.match(supplied) else "-")
    try:
        return await call_next(request)
    finally:
        REQUEST_ID.reset(token)
