"""Parsing an approved guideline into the rule profile the core reviews."""

from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .. import config
from ..guideline import formatting, parse

router = APIRouter()


@router.post("/guideline/profile")
async def extract_guideline_profile(
    department: str = Form(...),
    program: str = Form(...),
    submission_type: str = Form(...),
    template_version: str = Form(...),
    base_model: str = Form(config.DEFAULT_LLM_MODEL),
    pdf: UploadFile = File(...),
    # Seconds the model may read the guideline; the caller waits a little longer.
    model_budget_s: float | None = Form(None, gt=0),
) -> dict[str, Any]:
    """Parse the approved guideline PDF, then derive rules from its explicit text."""
    filename = pdf.filename or ""
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF guideline files are accepted.")
    try:
        return await parse.extract_profile(
            await pdf.read(),
            filename,
            department,
            program,
            submission_type,
            template_version,
            base_model,
            model_budget_s,
        )
    except parse.GuidelinePdfError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Guideline parsing failed: {e}") from e


@router.post("/format/profile")
async def extract_format_profile(request: formatting.FormatProfileRequest) -> dict[str, Any]:
    try:
        return await formatting.extract_format_profile(request)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=503, detail=f"Formatting profile extraction failed: {e}"
        ) from e
