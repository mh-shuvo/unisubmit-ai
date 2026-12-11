"""Guideline PDF to rule profile: the model reads each page, the fallback its text."""

import asyncio
from string import Template
from typing import Any

import fitz  # PyMuPDF

from .. import config
from ..llm import ollama, prompts
from ..llm.ollama import IncompleteOllamaResponse
from ..llm.parsing import parse_json_object
from ..logs import logger
from ..rag.chunking import chunk_text
from .audit import coverage_audit, program_guideline_consistency
from .cover import extract_cover_candidate
from .fallback import standard_text_rule_fallback
from .rules import merge_profiles


class GuidelinePdfError(ValueError):
    """A guideline PDF the parser cannot read, explained for the admin."""


def read_guideline_pdf(data: bytes) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Each page's text and the sample cover page (blocking: run it in a thread)."""
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        if doc.needs_pass:
            raise GuidelinePdfError("Password-protected guideline PDFs are not supported.")
        page_items = []
        for i, page in enumerate(doc):
            t = (page.get_text("text") or "").strip()
            if t:
                page_items.append({"page": i + 1, "text": t})
        if not page_items:
            raise GuidelinePdfError("No machine-readable text found in the guideline PDF.")
        return page_items, extract_cover_candidate(doc)
    finally:
        doc.close()


def guideline_payload(answer: str) -> dict[str, Any]:
    obj = parse_json_object(answer)
    if not isinstance(obj, dict):
        raise ValueError("Guideline response must be a JSON object")
    for key in ("deterministic_rules", "semantic_requirements"):
        if not isinstance(obj.get(key), list) or any(not isinstance(r, dict) for r in obj[key]):
            raise ValueError(f"{key} must be an array of objects")
    return obj


async def parse_guideline_chunks(
    page_items: list[dict[str, Any]],
    model: str,
    prompt_template: str,
    budget_s: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Parse each page piece by piece; `prompt_template` takes `$guideline_text`.

    After `budget_s` seconds no further piece is read, and the pieces already
    parsed are kept: the caller adds the text parser's rules for the rest.
    """
    combined: dict[str, Any] = {"deterministic_rules": [], "semantic_requirements": []}
    pieces = [
        (item["page"], piece)
        for item in page_items
        for piece in chunk_text(item["text"], chunk_size=3000, overlap=250)
    ]
    diagnostics: dict[str, Any] = {"total": len(pieces), "succeeded": 0, "skipped": 0, "errors": []}
    deadline = None if budget_s is None else asyncio.get_running_loop().time() + budget_s

    async def parse_piece(page: int, text: str, depth: int = 0) -> dict[str, Any]:
        prompt = Template(prompt_template).substitute(
            guideline_text=f"[GUIDELINE PAGE {page}]\n{text}"
        )
        try:
            answer = await ollama.call_ollama(model, prompt, json_mode=True)
            try:
                parsed = guideline_payload(answer)
            except ValueError:
                repaired = await ollama.call_ollama(
                    model, prompts.render("guideline_repair", output=answer), json_mode=True
                )
                parsed = guideline_payload(repaired)
            # Page provenance is supplied by the PDF, not guessed by the model.
            for key in ("deterministic_rules", "semantic_requirements"):
                for rule in parsed[key]:
                    rule["source_page"] = page
            return parsed
        except (IncompleteOllamaResponse, ValueError):
            if depth >= 2 or len(text) < 800:
                raise
            # Retry shorter source pieces instead of repairing truncated JSON.
            midpoint = len(text) // 2
            cut = text.rfind(" ", 0, midpoint)
            if cut < midpoint // 2:
                cut = midpoint
            left = await parse_piece(page, text[:cut], depth + 1)
            right = await parse_piece(page, text[cut:], depth + 1)
            return merge_profiles(left, right)

    for number, (page, piece) in enumerate(pieces, start=1):
        budget = asyncio.timeout_at(deadline)
        try:
            async with budget:
                parsed = await parse_piece(page, piece)
        except TimeoutError:
            if not budget.expired():
                raise
            diagnostics["skipped"] = len(pieces) - number + 1
            logger.warning(
                "Guideline model budget reached budget_s=%s parsed=%s/%s",
                budget_s,
                diagnostics["succeeded"],
                len(pieces),
            )
            diagnostics["errors"].append(
                f"The model's {budget_s:.0f}-second budget ran out at page {page}: "
                f"it read {diagnostics['succeeded']} of {len(pieces)} pieces, and the rest "
                "has the text parser's rules only; they require review."
            )
            break
        except Exception as exc:
            logger.exception("Guideline chunk failed page=%s chunk=%s", page, number)
            diagnostics["errors"].append(
                f"Page {page}, chunk {number}: {type(exc).__name__}: {exc}"
            )
        else:
            combined = merge_profiles(combined, parsed)
            diagnostics["succeeded"] += 1
    return combined, diagnostics


async def extract_profile(
    data: bytes,
    source_file: str,
    department: str,
    program: str,
    submission_type: str,
    template_version: str,
    base_model: str,
    budget_s: float | None = None,
) -> dict[str, Any]:
    """Parse the approved guideline PDF, then derive rules from its explicit text.

    `budget_s` bounds the model's part; None means `GUIDELINE_PARSE_SECONDS`.
    """
    page_items, cover = await asyncio.to_thread(read_guideline_pdf, data)
    # One bounded piece at a time: no silent 60k-character truncation.
    raw, chunk_diagnostics = await parse_guideline_chunks(
        page_items,
        base_model,
        prompts.load("guideline_profile"),
        budget_s or config.GUIDELINE_PARSE_SECONDS,
    )
    qwen_error = "; ".join(chunk_diagnostics["errors"])
    fallback = await asyncio.to_thread(standard_text_rule_fallback, page_items)
    profile = merge_profiles(raw, fallback)
    consistency = program_guideline_consistency(program, page_items)
    coverage = coverage_audit(page_items, profile)
    profile["cover_page"] = cover
    profile["consistency_check"] = consistency
    profile["coverage_audit"] = coverage
    profile["source_file"] = source_file
    profile["model"] = base_model
    profile["department"] = department
    profile["program"] = program
    profile["submission_type"] = submission_type
    profile["template_version"] = template_version
    profile["parser_diagnostics"] = {
        "qwen_json_parsed": chunk_diagnostics["total"] > 0
        and chunk_diagnostics["succeeded"] == chunk_diagnostics["total"],
        "qwen_chunks_total": chunk_diagnostics["total"],
        "qwen_chunks_succeeded": chunk_diagnostics["succeeded"],
        # Pieces the model's time budget left to the text parser alone.
        "qwen_chunks_skipped": chunk_diagnostics["skipped"],
        "qwen_partial": bool(chunk_diagnostics["succeeded"]) and bool(chunk_diagnostics["errors"]),
        "qwen_error": qwen_error,
        "fallback_rules_added": len(fallback.get("deterministic_rules", [])),
        "pages_with_text": len(page_items),
        "coverage_ok": coverage.get("coverage_ok", False),
        "missing_categories": coverage.get("missing_categories", []),
        "program_guideline_mismatch": consistency.get("mismatch", False),
        "consistency_note": consistency.get("note", ""),
        "activation_blocked": bool(consistency.get("mismatch")),
    }
    return {
        "status": "success",
        "profile": profile,
        "counts": {
            "deterministic_rules": len(profile["deterministic_rules"]),
            "semantic_requirements": len(profile["semantic_requirements"]),
            "cover_sample_detected": bool(cover.get("detected")),
        },
    }
