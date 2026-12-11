"""Embedding, indexing guideline PDFs, and searching the index."""

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from qdrant_client.models import PointStruct

from unisubmit_contracts.validation import COLLECTION_PATTERN

from .. import config
from ..rag import embeddings, store
from ..rag import pdf as pdf_reader
from ..rag.chunking import chunk_text
from ..runtime import runtime

router = APIRouter()

UPSERT_BATCH = 64


class EmbeddingRequest(BaseModel):
    texts: list[str]


class SearchRequest(BaseModel):
    collection: str | None = Field(default=None, pattern=COLLECTION_PATTERN)
    department: str
    program: str
    submission_type: str
    template_version: str
    query: str
    limit: int = Field(default=5, ge=1, le=100)


@router.post("/embed")
async def embed(request: EmbeddingRequest) -> dict[str, Any]:
    try:
        vectors = await asyncio.to_thread(embeddings.embed_texts, request.texts)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    return {
        "status": "success",
        "model": config.EMBEDDING_MODEL_NAME,
        "count": len(vectors),
        "dimension": len(vectors[0]) if vectors else 0,
        "vectors": vectors,
    }


@router.get("/rag/collections")
async def rag_collections() -> dict[str, Any]:
    client = runtime.qdrant_client
    if client is None or runtime.qdrant_status != "ready":
        raise HTTPException(status_code=503, detail=f"Qdrant unavailable: {runtime.qdrant_error}")

    result = await asyncio.to_thread(client.get_collections)

    return {
        "status": "success",
        "count": len(result.collections),
        "collections": [c.name for c in result.collections],
    }


@router.delete("/rag/collection/{collection_name}")
async def delete_rag_collection(collection_name: str) -> dict[str, str]:
    client = runtime.qdrant_client
    if client is None or runtime.qdrant_status != "ready":
        raise HTTPException(status_code=503, detail="Qdrant is not ready.")

    try:
        await asyncio.to_thread(client.delete_collection, collection_name)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    return {"status": "success", "deleted": collection_name}


@router.post("/rag/index-template")
async def index_template(
    department: str = Form(...),
    program: str = Form(...),
    submission_type: str = Form(...),
    template_version: str = Form(...),
    recreate: bool = Form(True),
    collection: str | None = Form(None),
    # Recorded in every point's payload, so an index can be traced to its tenant.
    university_id: int | None = Form(None),
    pdf: UploadFile = File(...),
) -> dict[str, Any]:
    filename = pdf.filename or ""
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF template files are accepted.")

    collection_name = store.resolve_collection(
        collection, department, program, submission_type, template_version
    )

    pages = await asyncio.to_thread(pdf_reader.extract_pdf_pages, await pdf.read())

    if not pages:
        raise HTTPException(
            status_code=400,
            detail=(
                "No machine-readable text was found in the PDF. "
                "Use a searchable PDF or add OCR support."
            ),
        )

    await asyncio.to_thread(store.ensure_collection, collection_name, recreate)

    payloads = [
        {
            "text": chunk,
            "page": page_item["page"],
            "chunk_index": idx,
            "department": department,
            "program": program,
            "submission_type": submission_type,
            "template_version": template_version,
            "university_id": university_id,
            "source_file": filename,
        }
        for page_item in pages
        for idx, chunk in enumerate(chunk_text(page_item["text"]))
    ]

    if not payloads:
        raise HTTPException(status_code=400, detail="No chunks could be generated from the PDF.")

    vectors = await asyncio.to_thread(embeddings.embed_texts, [p["text"] for p in payloads])
    points = [
        PointStruct(id=str(uuid.uuid4()), vector=vector, payload=payload)
        for payload, vector in zip(payloads, vectors, strict=True)
    ]

    client = runtime.qdrant_client
    if client is None:
        raise HTTPException(status_code=503, detail="Qdrant is not ready.")
    for i in range(0, len(points), UPSERT_BATCH):
        await asyncio.to_thread(
            client.upsert,
            collection_name=collection_name,
            points=points[i : i + UPSERT_BATCH],
            wait=True,
        )

    return {
        "status": "success",
        "collection": collection_name,
        "source_file": filename,
        "pages_with_text": len(pages),
        "chunks_indexed": len(points),
        "embedding_model": config.EMBEDDING_MODEL_NAME,
        "vector_size": config.VECTOR_SIZE,
    }


@router.post("/rag/search")
async def rag_search(request: SearchRequest) -> dict[str, Any]:
    collection_name = store.resolve_collection(
        request.collection,
        request.department,
        request.program,
        request.submission_type,
        request.template_version,
    )

    try:
        hits = await asyncio.to_thread(
            store.retrieve_chunks, collection_name, request.query, request.limit
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    return {
        "status": "success",
        "collection": collection_name,
        "query": request.query,
        "count": len(hits),
        "results": hits,
    }
