"""The typed AI-service client: `/v1` first, the unversioned paths for older services (P6.5)."""

import asyncio
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest

from unisubmit import ai_service_client as client
from unisubmit.ai_service_client import AiServiceClient, AIServiceError
from unisubmit_contracts import ValidateRequest

URL = "http://ai.test"
REQUEST = ValidateRequest(
    department="CSE",
    program="M.Sc.",
    submission_type="Thesis",
    template_version="1",
    student_text="Abstract",
)


def serve(answer: Any, seen: list[httpx.Request]) -> Any:
    """Stands in for `httpx.AsyncClient`: `answer(path)` gives the status and body."""
    real = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        status, body = answer(request.url.path)
        return httpx.Response(status, json=body)

    return lambda *a, **k: real(*a, **{**k, "transport": httpx.MockTransport(handler)})


def validate(answer: Any) -> tuple[Any, list[httpx.Request]]:
    seen: list[httpx.Request] = []
    with patch.object(client.httpx, "AsyncClient", serve(answer, seen)):
        result = asyncio.run(AiServiceClient(URL).validate(REQUEST))
    return result, seen


def without_v1(path: str) -> tuple[int, dict[str, Any]]:
    if path.startswith("/v1/"):
        return 404, {"detail": "Not Found"}
    return 200, {"status": "success"}


def test_calls_the_versioned_path() -> None:
    _, seen = validate(lambda path: (200, {"status": "success"}))
    assert [r.url.path for r in seen] == ["/v1/rag/validate"]


def test_falls_back_to_the_unversioned_path_for_an_older_service() -> None:
    result, _ = validate(without_v1)
    assert result == {"status": "success"}


def test_a_routes_own_not_found_is_not_retried() -> None:
    with pytest.raises(AIServiceError, match="No relevant guideline context"):
        validate(lambda path: (404, {"detail": "No relevant guideline context was retrieved."}))


def test_unset_fields_are_left_out_for_services_that_reject_null() -> None:
    _, seen = validate(lambda path: (200, {}))
    assert "base_model" not in json.loads(seen[0].content)


def test_fallback_sends_the_pdf_again(tmp_path: Path) -> None:
    pdf = tmp_path / "g.pdf"
    pdf.write_bytes(b"%PDF-1.4 guideline")
    seen: list[httpx.Request] = []
    with patch.object(client.httpx, "AsyncClient", serve(without_v1, seen)):
        asyncio.run(AiServiceClient(URL).parse_guideline({"program": "M.Sc."}, str(pdf)))
    assert b"%PDF-1.4 guideline" in seen[-1].content


def test_guideline_parsing_sends_its_budget_and_waits_a_margin_longer(tmp_path: Path) -> None:
    pdf = tmp_path / "g.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    seen: list[httpx.Request] = []
    waits: list[Any] = []
    serving = serve(lambda path: (200, {"status": "success"}), seen)

    def factory(*a: Any, **k: Any) -> Any:
        waits.append(k["timeout"])
        return serving(*a, **k)

    with patch.object(client.httpx, "AsyncClient", factory):
        asyncio.run(AiServiceClient(URL).parse_guideline({}, str(pdf)))
    budget = client.get_settings().guideline_parse_budget_s
    assert (f'name="model_budget_s"\r\n\r\n{budget}'.encode() in seen[0].content, waits) == (
        True,
        [budget + client.AI_RESPONSE_MARGIN_S],
    )


def test_health_falls_back_to_the_unversioned_probe() -> None:
    seen: list[httpx.Request] = []
    real = httpx.Client

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        status, body = without_v1(request.url.path)
        return httpx.Response(status, json=body)

    def factory(*a: Any, **k: Any) -> httpx.Client:
        return real(*a, **{**k, "transport": httpx.MockTransport(handler)})

    with patch.object(client.httpx, "Client", factory):
        assert AiServiceClient(URL).health()["online"] is True
