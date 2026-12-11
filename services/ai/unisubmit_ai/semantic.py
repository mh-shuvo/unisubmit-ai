"""Semantic validation: the model judges each parsed requirement against the thesis."""

import asyncio
import json
import re
import uuid
from typing import Any

from fastapi import HTTPException

from unisubmit_contracts import (
    ValidateRequest,
    ValidateResponse,
    merge_semantic_duplicates,
    semantic_norm,
)

from . import config
from .llm import ollama, prompts
from .llm.parsing import parse_json_object
from .logs import logger
from .rag import store


def extract_target_section(student_text: str, target_section: str) -> str:
    """Best-effort section extraction from plain PDF text.

    Returns "" when there is no target section to isolate. The full document is
    already supplied once in the prompt, so returning it here would repeat it for
    every rule and overflow the model's context window.
    """
    text = student_text or ""
    target = (target_section or "").strip()
    if not target:
        return ""
    lines = text.splitlines()
    norm_target = semantic_norm(target)
    start = None
    heading_re = re.compile(r"^\s*(?:chapter\s+\d+\s*[:.\-]?\s*)?(.+?)\s*$", re.I)
    for i, line in enumerate(lines):
        raw = line.strip()
        if not raw:
            continue
        m = heading_re.match(raw)
        candidate = semantic_norm(m.group(1) if m else raw)
        if (
            candidate == norm_target
            or candidate.startswith(norm_target + " ")
            or norm_target.startswith(candidate + " ")
        ):
            start = i
            break
    if start is None:
        return ""
    out: list[str] = []
    # stop at next strong all-caps/chapter heading after some content
    for j in range(start, min(len(lines), start + 350)):
        raw = lines[j].strip()
        if j > start + 1 and raw:
            letters = "".join(ch for ch in raw if ch.isalpha())
            is_caps = bool(letters) and letters == letters.upper() and len(raw) < 120
            is_chapter = bool(re.match(r"^CHAPTER\s+\d+", raw, re.I))
            if (is_caps or is_chapter) and len(out) > 3:
                break
        out.append(lines[j])
    # Kept small on purpose: this text is repeated once per rule, so a generous
    # cap here multiplies across the rule set and overflows the context window.
    return "\n".join(out).strip()[: config.SECTION_EVIDENCE_CHARS]


def validation_payload(text: str) -> dict[str, Any]:
    payload = parse_json_object(text)
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object")
    results = payload.get("semantic_results")
    if not isinstance(results, list) or any(not isinstance(x, dict) for x in results):
        raise ValueError("semantic_results must be an array of objects")
    suggestions = payload.get("improvement_suggestions", [])
    if not isinstance(suggestions, list) or any(not isinstance(x, str) for x in suggestions):
        raise ValueError("improvement_suggestions must be an array of strings")
    if not isinstance(payload.get("grounding_note", ""), str):
        raise ValueError("grounding_note must be a string")
    return payload


async def validate(request: ValidateRequest) -> ValidateResponse:
    """Judge every explicit requirement in batches, grounded in the retrieved guideline."""
    model = request.base_model or config.DEFAULT_LLM_MODEL
    collection_name = store.resolve_collection(
        request.collection,
        request.department,
        request.program,
        request.submission_type,
        request.template_version,
    )
    explicit = []
    for idx, supplied in enumerate((request.explicit_requirements or [])[:80], start=1):
        if not isinstance(supplied, dict):
            continue
        req = dict(supplied)
        req["semantic_id"] = str(req.get("semantic_id") or req.get("rule_id") or f"SEM-{idx:03d}")
        req["requirement"] = str(req.get("requirement") or "").strip()
        req["target_section"] = str(
            req.get("target_section") or req.get("source_section") or ""
        ).strip()
        severity = (
            str(
                req.get("final_severity")
                or (
                    "Warning"
                    if str(req.get("mandatory", True)).lower() in {"false", "0"}
                    else "Mandatory"
                )
            )
            .strip()
            .title()
        )
        if severity == "Ignore" or req.get("enabled") is False:
            continue
        if severity not in {"Mandatory", "Warning", "Recommendation"}:
            raise HTTPException(status_code=422, detail=f"Invalid semantic severity: {severity}")
        req["final_severity"] = severity
        if req["requirement"]:
            explicit.append(req)
    explicit = merge_semantic_duplicates(explicit)
    # Ensure stable IDs after deduplication.
    used_ids = set()
    for idx, req in enumerate(explicit, start=1):
        semantic_id = str(req.get("semantic_id") or f"SEM-{idx:03d}")
        while semantic_id in used_ids:
            semantic_id += f"-{idx}"
        req["semantic_id"] = semantic_id
        used_ids.add(semantic_id)
        # Only carry targeted evidence when a section was actually isolated. An
        # empty value would repeat the whole document once per rule.
        section_text = extract_target_section(request.student_text, req.get("target_section", ""))
        if section_text:
            req["student_section_text"] = section_text
        else:
            req.pop("student_section_text", None)
    try:
        # Embedding and Qdrant are blocking calls; on the event loop they froze
        # every other request, /health included (DEF-033).
        hits = await asyncio.to_thread(
            store.retrieve_chunks, collection_name, request.query, request.limit
        )
        seen = {(h.get("page"), h.get("text")) for h in hits}
        for req in explicit[:40]:
            more = await asyncio.to_thread(
                store.retrieve_chunks, collection_name, req["requirement"], 3
            )
            for h in more:
                k = (h.get("page"), h.get("text"))
                if k not in seen:
                    seen.add(k)
                    hits.append(h)
        hits = sorted(hits, key=lambda x: x.get("score", 0), reverse=True)[
            : config.SEMANTIC_CONTEXT_CHUNKS
        ]
    except Exception as e:
        logger.exception("RAG retrieval failed collection=%s", collection_name)
        code = 404 if getattr(e, "status_code", None) == 404 else 503
        raise HTTPException(
            status_code=code, detail=f"RAG retrieval failed for {collection_name}: {e}"
        ) from e
    if not hits:
        raise HTTPException(
            status_code=404,
            detail="No relevant guideline context was retrieved for this submission.",
        )
    context = "\n\n".join(
        f"[SOURCE {i} | Page {h['page']} | Score {h['score']:.4f}]\n{h['text']}"
        for i, h in enumerate(hits, 1)
    )
    batches = [
        explicit[i : i + config.SEMANTIC_BATCH_SIZE]
        for i in range(0, len(explicit), config.SEMANTIC_BATCH_SIZE)
    ] or [[]]
    returned = {}
    suggestion_pool: list[str] = []
    grounding_notes = []
    failed_batches = []
    for batch_no, batch in enumerate(batches, start=1):
        prompt = prompts.render(
            "semantic_validation",
            count=len(batch),
            requirements=json.dumps(batch, ensure_ascii=False),
            context=context,
            student_text=request.student_text[: config.SEMANTIC_STUDENT_CHARS],
        )
        try:
            raw = await ollama.call_ollama(model, prompt, json_mode=True)
        except Exception as e:
            logger.exception(
                "Ollama semantic generation failed model=%s batch=%s/%s",
                model,
                batch_no,
                len(batches),
            )
            # str() on a timeout is empty, which yields a detail with no reason at
            # all. Always name the exception type and which batch overran.
            raise HTTPException(
                status_code=503,
                detail=f"Local LLM unavailable on semantic batch {batch_no}/{len(batches)}: "
                f"{type(e).__name__}: {e}".rstrip(": "),
            ) from e
        try:
            payload = validation_payload(raw)
        except ValueError as initial_error:
            # Log shape/length only; student text and model output are private.
            logger.warning(
                "Qwen semantic JSON invalid (%s) batch=%s/%s; response_chars=%s; repairing once",
                initial_error,
                batch_no,
                len(batches),
                len(raw),
            )
            repair = prompts.render("semantic_repair", output=raw[:24000])
            try:
                repaired = await ollama.call_ollama(model, repair, json_mode=True)
                payload = validation_payload(repaired)
            except Exception:
                # One unusable batch must not discard the batches that succeeded;
                # its rules stay NOT VERIFIED and the gap is reported.
                logger.exception(
                    "Qwen semantic JSON unusable after repair model=%s batch=%s/%s",
                    model,
                    batch_no,
                    len(batches),
                )
                failed_batches.append(batch_no)
                continue
        for x in payload.get("semantic_results") or []:
            if isinstance(x, dict) and x.get("semantic_id"):
                returned[str(x.get("semantic_id"))] = x
        suggestion_pool.extend(payload.get("improvement_suggestions") or [])
        note = str(payload.get("grounding_note") or "").strip()
        if note:
            grounding_notes.append(note)
    if failed_batches and len(failed_batches) == len(batches):
        raise HTTPException(
            status_code=502,
            detail="Semantic validation JSON invalid after one repair for every batch",
        )
    payload = {
        "improvement_suggestions": suggestion_pool,
        "grounding_note": " ".join(grounding_notes),
    }
    semantic = []
    for req in explicit:
        item = returned.get(req["semantic_id"], {})
        sev = req.get("final_severity") or "Mandatory"
        st = str(item.get("status") or "NOT VERIFIED").upper().replace("_", " ")
        if st not in {"PASS", "FAIL", "WARNING", "NOT VERIFIED"}:
            st = "NOT VERIFIED"
        if st == "FAIL" and sev != "Mandatory":
            st = "WARNING"
        semantic.append(
            {
                "category": "Semantic Compliance",
                "semantic_id": req["semantic_id"],
                "name": req["requirement"],
                "requirement": req["requirement"],
                "severity": sev,
                "status": st,
                "message": str(
                    item.get("message")
                    or (
                        "Requirement satisfied."
                        if st == "PASS"
                        else "The requirement could not be fully verified."
                    )
                ).strip(),
                "detected": str(
                    item.get("detected_evidence")
                    or ("Satisfied" if st == "PASS" else "Insufficient evidence")
                ).strip(),
                "correction": str(item.get("correction") or "").strip(),
                "source_page": item.get("source_page") or req.get("source_page"),
                "source_pages": req.get("source_pages")
                or ([req.get("source_page")] if req.get("source_page") else []),
                "source_section": str(
                    item.get("source_section") or req.get("source_section") or ""
                ).strip(),
                "source_text": str(
                    item.get("source_evidence") or req.get("evidence") or ""
                ).strip()[:800],
                "confidence": item.get("confidence"),
                "source_type": req.get("source_type")
                or ("Manual Semantic Rule" if req.get("manual") else "Guideline-derived"),
                "affected_pages": [],
                "occurrences": [],
            }
        )
    suggestions = [
        str(x).strip() for x in (payload.get("improvement_suggestions") or []) if str(x).strip()
    ]
    grounding = str(payload.get("grounding_note") or "").strip()
    overall = (
        "PARTIAL"
        if not semantic
        else (
            "FAIL"
            if any(r["severity"] == "Mandatory" and r["status"] == "FAIL" for r in semantic)
            else ("PARTIAL" if any(r["status"] == "NOT VERIFIED" for r in semantic) else "PASS")
        )
    )
    comp = [f"- Status: {overall}"]
    corrections = []
    for r in semantic:
        src = f"Page {r['source_page']}" if r.get("source_page") else "approved guideline"
        comp.append(f"- **{r['status']} - {r['name']}**: {r['message']} [{src}]")
        if r["severity"] == "Mandatory" and r["status"] == "FAIL" and r.get("correction"):
            corrections.append(f"- {r['correction']} [{src}]")
    if not corrections:
        corrections = ["- No guideline-supported mandatory semantic correction was reported."]
    if not suggestions:
        suggestions = ["No additional improvement suggestion was generated."]
    if failed_batches:
        grounding = (
            f"{grounding} Note: {len(failed_batches)} of {len(batches)} semantic "
            "batches returned unusable output, so some rules remain NOT VERIFIED."
        ).strip()
    response = (
        "## COMPLIANCE ASSESSMENT\n"
        + "\n".join(comp)
        + "\n\n## REQUIRED CORRECTIONS\n"
        + "\n".join(corrections)
        + "\n\n## IMPROVEMENT SUGGESTIONS\n"
        + "\n".join("- " + x for x in suggestions)
        + "\n\n## GROUNDING NOTE\n- "
        + (grounding or "Retrieved context was used for the rule-by-rule semantic review.")
    )
    return ValidateResponse(
        status="success",
        run_id="RAG-" + uuid.uuid4().hex[:10].upper(),
        collection=collection_name,
        model=model,
        retrieved_sources=hits,
        response=response,
        semantic_results=semantic,
        semantic_overall_status=overall,
        semantic_batches=len(batches),
        semantic_batches_failed=failed_batches,
    )
