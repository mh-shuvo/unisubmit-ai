"""Semantic validation of a thesis against its indexed guideline."""

import uuid

from fastapi import APIRouter, HTTPException

from unisubmit_contracts import ValidateRequest, ValidateResponse

from .. import semantic
from ..logs import logger

router = APIRouter()


@router.post("/rag/validate")
async def rag_validate(request: ValidateRequest) -> ValidateResponse:
    try:
        return await semantic.validate(request)
    except HTTPException:
        raise
    except Exception as exc:
        error_id = uuid.uuid4().hex[:12]
        logger.exception("Unexpected RAG validation failure error_id=%s", error_id)
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected validation failure. See AI service log: {error_id}",
        ) from exc
