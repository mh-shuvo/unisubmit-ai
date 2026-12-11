"""P6.6: the core's client against the real AI service app, in-process.

Only the model and the vector search are fakes: the request the worker builds,
the client, the AI service's routes, validation and JSON handling are all real.
"""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import fitz
import httpx

from conftest import TEST_AI_TOKEN
from unisubmit import ai_service_client as client
from unisubmit.models import ProfileStatus
from unisubmit.validation.semantic import semantic_validation_payload
from unisubmit_ai import config as ai_config
from unisubmit_ai.llm import ollama
from unisubmit_ai.main import app as ai_app
from unisubmit_ai.rag import store
from unisubmit_contracts import GuidelineProfileResponse, ValidateResponse

URL = "http://ai.test"
HITS = [{"score": 0.9, "text": "The abstract must not exceed one page.", "page": 4}]
REQUIREMENT = {
    "semantic_id": "SEM-001",
    "requirement": "The abstract must not exceed one page.",
    "final_severity": "Mandatory",
}


def through_ai_app(llm_answer: dict[str, Any], call: Any) -> Any:
    """Run `call()` with the core's HTTP client wired to the AI app."""
    real = httpx.AsyncClient
    transport = httpx.ASGITransport(app=ai_app)
    with (
        patch.object(ai_config, "AI_SERVICE_TOKEN", TEST_AI_TOKEN),
        patch.object(ollama, "call_ollama", new=AsyncMock(return_value=json.dumps(llm_answer))),
        patch.object(store, "retrieve_chunks", return_value=HITS),
        patch.object(
            client.httpx, "AsyncClient", lambda *a, **k: real(*a, transport=transport, **k)
        ),
    ):
        return asyncio.run(call())


def test_the_workers_validation_request_gets_a_contract_response() -> None:
    guideline = SimpleNamespace(
        template=SimpleNamespace(submission_type="Thesis"),
        version="1",
        rag_collection="tv_1",
        format_profile_status=ProfileStatus.ACTIVE,
    )
    program = SimpleNamespace(unit_name="CSE", name="M.Sc. (CSE)")
    request = semantic_validation_payload(
        program,
        guideline,
        {"semantic_requirements": [REQUIREMENT]},
        "ABSTRACT\nTwo pages of abstract.",
        "qwen3:14b",
    )
    answer = {"semantic_results": [{"semantic_id": "SEM-001", "status": "FAIL"}]}
    result = through_ai_app(answer, lambda: client.rag_validate(URL, request))
    assert [r.status for r in ValidateResponse.model_validate(result).semantic_results] == ["FAIL"]


def test_guideline_parsing_returns_a_contract_profile(tmp_path: Path) -> None:
    pdf = tmp_path / "guideline.pdf"
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Abstract: 250 to 300 words.")
    doc.save(pdf)
    doc.close()
    answer = {"deterministic_rules": [], "semantic_requirements": [REQUIREMENT]}
    fields = {"department": "CSE", "program": "M.Sc.", "submission_type": "Thesis"}
    result = through_ai_app(
        answer,
        lambda: client.parse_guideline_profile(URL, {**fields, "template_version": "1"}, str(pdf)),
    )
    profile = GuidelineProfileResponse.model_validate(result).profile
    assert [r["requirement"] for r in profile.semantic_requirements] == [REQUIREMENT["requirement"]]
