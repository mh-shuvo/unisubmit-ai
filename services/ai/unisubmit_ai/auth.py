"""The bearer token the web app presents on every call (DEF-029)."""

import hmac

from fastapi import HTTPException, Request

from . import config

# P6.4: the versioned API. The unversioned paths stay as aliases.
API_PREFIX = "/v1"
# Liveness probes answer without a token.
OPEN_PATHS = {"/", "/health", f"{API_PREFIX}/", f"{API_PREFIX}/health"}


async def require_service_token(request: Request) -> None:
    if request.url.path in OPEN_PATHS:
        return
    # Read at call time, so the token can be swapped in tests.
    token = config.AI_SERVICE_TOKEN
    if not token:
        raise HTTPException(status_code=503, detail="AI_SERVICE_TOKEN is not configured.")
    supplied = request.headers.get("authorization", "")
    expected = f"Bearer {token}"
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Missing or invalid service token.")


def token_ok() -> bool:
    """Whether the configured token is long enough to start the service with."""
    return bool(config.AI_SERVICE_TOKEN) and len(config.AI_SERVICE_TOKEN or "") >= (
        config.MIN_TOKEN_LENGTH
    )
