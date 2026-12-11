"""Calls to the AI service, over HTTP only (the import contract forbids anything else).

`AiServiceClient` speaks the versioned API (P6.5). It falls back to the
unversioned paths when the AI service predates `/v1`, so the two services can
be upgraded in either order. The module-level functions are the call sites the
worker, the admin page and `tools/measure_validation.py` use.
"""

import asyncio
import logging
from pathlib import Path
from typing import Any

import httpx

from unisubmit_contracts import ValidateRequest

from .core.config import AI_RESPONSE_MARGIN_S, get_settings
from .core.logging import REQUEST_ID_HEADER, current_request_id

logger = logging.getLogger("unisubmit.ai_client")

API_PREFIX = "/v1"
TRANSIENT_STATUSES = {429, 502, 503, 504}
NOT_FOUND = 404


def _auth() -> dict[str, str]:
    """The AI service rejects calls without the shared token (DEF-029). The
    request ID lets its log lines be matched with ours (P4.7)."""
    headers = {"Authorization": f"Bearer {get_settings().ai_service_token.get_secret_value()}"}
    if request_id := current_request_id():
        headers[REQUEST_ID_HEADER] = request_id
    return headers


def _detail(response: httpx.Response) -> object:
    try:
        return response.json().get("detail")
    except (ValueError, AttributeError):
        return None


def _route_missing(response: httpx.Response) -> bool:
    """FastAPI's answer for an unknown path: an AI service without `/v1`.

    The routes' own 404s (no guideline context, say) carry another detail.
    """
    return response.status_code == NOT_FOUND and _detail(response) == "Not Found"


class AIServiceError(RuntimeError):
    """A failed AI-service call. `transient` when a retry may succeed: the
    service was unreachable, timed out or answered 429, 502, 503 or 504."""

    def __init__(self, message: str, *, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


def _service_error(action: str, exc: httpx.HTTPError) -> AIServiceError:
    if isinstance(exc, httpx.HTTPStatusError):
        try:
            detail = exc.response.json().get("detail", "No service error detail")
        except (ValueError, AttributeError):
            detail = "Non-JSON error response; inspect the AI service log"
        code = exc.response.status_code
        logger.error("%s HTTP %s: %s", action, code, detail)
        return AIServiceError(
            f"{action} HTTP {code}: {detail}", transient=code in TRANSIENT_STATUSES
        )
    logger.error("%s request failed: %s: %s", action, type(exc).__name__, exc)
    return AIServiceError(
        f"{action} request failed: {type(exc).__name__}: {exc}",
        transient=isinstance(exc, httpx.TransportError),
    )


class AiServiceClient:
    """One AI service, at `base_url`. Calls raise `AIServiceError` on failure."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    def health(self) -> dict[str, Any]:
        """Synchronous so the admin page can call it from a plain `def` route (DEF-025)."""
        try:
            with httpx.Client(timeout=4, headers=_auth()) as c:
                r = c.get(self.base_url + API_PREFIX + "/health")
                if _route_missing(r):
                    r = c.get(self.base_url + "/health")
                r.raise_for_status()
                return {"online": True, "data": r.json()}
        except (httpx.HTTPError, ValueError) as e:
            return {"online": False, "error": str(e)}

    async def _post(self, action: str, path: str, seconds: float, **request: Any) -> Any:
        try:
            async with httpx.AsyncClient(timeout=seconds, headers=_auth()) as c:
                r = await c.post(self.base_url + API_PREFIX + path, **request)
                if _route_missing(r):
                    r = await c.post(self.base_url + path, **request)
                r.raise_for_status()
                return r.json()
        except httpx.HTTPError as exc:
            raise _service_error(action, exc) from exc

    async def _upload(
        self, action: str, path: str, seconds: float, fields: dict[str, str], pdf_path: str
    ) -> Any:
        # Read once, so the fallback to the unversioned path can send it again.
        pdf = await asyncio.to_thread(Path(pdf_path).read_bytes)
        return await self._post(
            action,
            path,
            seconds,
            data=fields,
            files={"pdf": ("guideline.pdf", pdf, "application/pdf")},
        )

    async def validate(self, request: ValidateRequest | dict[str, Any]) -> Any:
        """The semantic verdicts, as the service sent them: the caller confines
        the model's rows before trusting them (P4.9)."""
        body = (
            # Unset fields are left out: services before P6.1 reject a null model.
            request.model_dump(mode="json", exclude_none=True)
            if isinstance(request, ValidateRequest)
            else request
        )
        # One local-LLM call per batch of rules: the time grows with the rule set.
        seconds = get_settings().rag_validate_timeout_s
        return await self._post("AI validation", "/rag/validate", seconds, json=body)

    async def index_template(self, fields: dict[str, str], pdf_path: str) -> Any:
        return await self._upload(
            "Guideline indexing", "/rag/index-template", 300, fields, pdf_path
        )

    async def parse_guideline(self, fields: dict[str, str], pdf_path: str) -> Any:
        """The service stops the model after the budget and answers with what it has,
        so waiting a margin longer always receives that answer. A service from before
        the budget ignores it and keeps its own 1,500 s."""
        budget = get_settings().guideline_parse_budget_s
        return await self._upload(
            "Guideline parsing",
            "/guideline/profile",
            budget + AI_RESPONSE_MARGIN_S,
            {**fields, "model_budget_s": str(budget)},
            pdf_path,
        )

    async def format_profile(self, payload: dict[str, Any]) -> Any:
        return await self._post("Formatting profile", "/format/profile", 300, json=payload)


def health(service_url: str) -> dict[str, Any]:
    return AiServiceClient(service_url).health()


async def rag_validate(service_url: str, request: ValidateRequest | dict[str, Any]) -> Any:
    return await AiServiceClient(service_url).validate(request)


async def index_template(service_url: str, fields: dict[str, str], pdf_path: str) -> Any:
    """Raises AIServiceError when the call fails."""
    return await AiServiceClient(service_url).index_template(fields, pdf_path)


async def extract_format_profile(service_url: str, payload: dict[str, Any]) -> Any:
    try:
        return await AiServiceClient(service_url).format_profile(payload)
    except (AIServiceError, ValueError) as e:
        return {"status": "error", "detail": str(e)}


async def parse_guideline_profile(service_url: str, fields: dict[str, str], pdf_path: str) -> Any:
    """Raises AIServiceError when the call fails."""
    return await AiServiceClient(service_url).parse_guideline(fields, pdf_path)
