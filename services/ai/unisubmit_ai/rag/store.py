"""Guideline chunks in Qdrant: one collection per template version (DEF-032)."""

import re
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import HTTPException
from qdrant_client.models import Distance, ScoredPoint, VectorParams

from unisubmit_contracts.validation import COLLECTION_PATTERN

from .. import config
from ..logs import logger
from ..runtime import runtime
from . import embeddings

# Qdrant answers these when the server predates the query endpoint.
QUERY_API_MISSING = {404, 405, 501}


def slugify(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9]+", "_", value)
    value = re.sub(r"_+", "_", value).strip("_")
    return value or "unknown"


def make_collection_name(
    department: str,
    program: str,
    submission_type: str,
    template_version: str,
) -> str:
    """Legacy naming, kept for collections indexed before DEF-032.

    Display names are not unique and slugify alike ("M.Sc. (CSE)" and
    "M.Sc. CSE"), so two guidelines could share, and overwrite, one collection.
    """
    return "_".join(
        [
            slugify(department),
            slugify(program),
            slugify(submission_type),
            slugify(template_version),
        ]
    )


def resolve_collection(
    collection: str | None,
    department: str,
    program: str,
    submission_type: str,
    template_version: str,
) -> str:
    if collection is None:
        return make_collection_name(department, program, submission_type, template_version)
    if not re.fullmatch(COLLECTION_PATTERN, collection):
        raise HTTPException(status_code=422, detail="Invalid collection name.")
    return collection


def ensure_collection(collection_name: str, recreate: bool = False) -> None:
    client = runtime.qdrant_client
    if client is None or runtime.qdrant_status != "ready":
        raise RuntimeError(f"Qdrant unavailable: {runtime.qdrant_error}")

    existing = {c.name for c in client.get_collections().collections}

    if recreate and collection_name in existing:
        client.delete_collection(collection_name)
        existing.remove(collection_name)

    if collection_name not in existing:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=config.VECTOR_SIZE, distance=Distance.COSINE),
        )


def retrieve_chunks(collection_name: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
    """The chunks nearest to `query` (blocking: call it from a worker thread)."""
    client = runtime.qdrant_client
    if client is None or runtime.qdrant_status != "ready":
        raise RuntimeError("Qdrant is not ready.")

    vector = embeddings.embed_texts([query])[0]

    # Keep compatibility checks enabled. Older servers lack /points/query.
    def legacy_search() -> list[ScoredPoint]:
        search = getattr(client, "search", None)
        if callable(search):
            found: list[ScoredPoint] = search(
                collection_name=collection_name,
                query_vector=vector,
                limit=limit,
                with_payload=True,
            )
            return found
        # New clients also removed the generated legacy search model/API.
        headers = {"api-key": config.QDRANT_API_KEY} if config.QDRANT_API_KEY else {}
        response = httpx.post(
            config.QDRANT_URL.rstrip("/")
            + "/collections/"
            + quote(collection_name, safe="")
            + "/points/search",
            json={"vector": vector, "limit": limit, "with_payload": True},
            headers=headers,
            timeout=30,
        )
        response.raise_for_status()
        return [ScoredPoint.model_validate(point) for point in response.json()["result"]]

    if not callable(getattr(client, "query_points", None)):
        points = legacy_search()
    else:
        try:
            result = client.query_points(
                collection_name=collection_name,
                query=vector,
                limit=limit,
                with_payload=True,
            )
            points = result.points
        except Exception as exc:
            if getattr(exc, "status_code", None) not in QUERY_API_MISSING:
                raise
            # A missing collection also produces 404. Never mask it as an API mismatch.
            client.get_collection(collection_name=collection_name)
            logger.warning("Qdrant query endpoint unavailable; using legacy dense search")
            points = legacy_search()

    hits = []

    for point in points:
        payload = point.payload or {}

        hits.append(
            {
                "score": point.score,
                "text": payload.get("text", ""),
                "page": payload.get("page"),
                "chunk_index": payload.get("chunk_index"),
                "department": payload.get("department"),
                "program": payload.get("program"),
                "submission_type": payload.get("submission_type"),
                "template_version": payload.get("template_version"),
            }
        )

    return hits
