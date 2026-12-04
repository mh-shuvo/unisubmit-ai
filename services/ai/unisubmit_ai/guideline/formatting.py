"""Formatting rules retrieved from an indexed guideline (the older, RAG-based profile)."""

import asyncio
from typing import Any

from pydantic import BaseModel, Field

from unisubmit_contracts.validation import COLLECTION_PATTERN

from .. import config
from ..llm import ollama, prompts
from ..llm.parsing import parse_json_object
from ..logs import logger
from ..rag import store

QUERIES = (
    "formatting requirements font font size typeface margins page size line spacing page numbering",
    "document format layout A4 margin Times New Roman Arial spacing formatting style",
    "thesis project report formatting instructions page setup typography",
)
MAX_SOURCES = 18


class FormatProfileRequest(BaseModel):
    collection: str | None = Field(default=None, pattern=COLLECTION_PATTERN)
    department: str
    program: str
    submission_type: str
    template_version: str
    base_model: str = config.DEFAULT_LLM_MODEL
    limit: int = 10


async def extract_format_profile(request: FormatProfileRequest) -> dict[str, Any]:
    """Raises on a model failure; the caller reports it."""
    collection_name = store.resolve_collection(
        request.collection,
        request.department,
        request.program,
        request.submission_type,
        request.template_version,
    )
    merged = []
    seen = set()
    for q in QUERIES:
        try:
            hits = await asyncio.to_thread(store.retrieve_chunks, collection_name, q, request.limit)
        except Exception:
            # One failed query still leaves the others' context.
            logger.exception("Formatting context query failed collection=%s", collection_name)
            continue
        for h in hits:
            key = (h.get("page"), h.get("text"))
            if key not in seen:
                seen.add(key)
                merged.append(h)
    merged = sorted(merged, key=lambda x: x.get("score", 0), reverse=True)[:MAX_SOURCES]
    context = "\n\n".join(
        [
            f"[SOURCE {i + 1} | Page {h.get('page')}]\n{h.get('text', '')}"
            for i, h in enumerate(merged)
        ]
    )
    answer = await ollama.call_ollama(
        request.base_model, prompts.render("format_profile", context=context)
    )
    profile = parse_json_object(answer) or {"rules": []}
    profile["collection"] = collection_name
    profile["model"] = request.base_model
    return {"status": "success", "profile": profile, "retrieved_sources": merged}
