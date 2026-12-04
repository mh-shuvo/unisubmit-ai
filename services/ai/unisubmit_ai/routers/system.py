"""Liveness and readiness probes; both answer without the service token."""

from typing import Any

from fastapi import APIRouter

from .. import config
from ..llm import ollama
from ..runtime import embedding_device, runtime

router = APIRouter()


@router.get("/")
async def root() -> dict[str, str]:
    return {
        "service": "UniSubmit AI Service",
        "status": "online",
        "version": config.APP_VERSION,
    }


@router.get("/health")
async def health() -> dict[str, Any]:
    ollama_status = "error"
    models: list[str] = []
    ollama_error = None

    try:
        models = await ollama.installed_models()
        ollama_status = "ready"
    except Exception as e:  # noqa: BLE001 - reported in the response
        ollama_error = str(e)

    rag_ready = (
        ollama_status == "ready"
        and runtime.embedding_status == "ready"
        and runtime.qdrant_status == "ready"
    )

    return {
        "status": "online",
        "version": config.APP_VERSION,
        "ollama": {
            "url": config.OLLAMA_URL,
            "status": ollama_status,
            "models": models,
            "default_model": config.DEFAULT_LLM_MODEL,
            "error": ollama_error,
        },
        "embedding": {
            "model": config.EMBEDDING_MODEL_NAME,
            "device": embedding_device(),
            "status": runtime.embedding_status,
            "error": runtime.embedding_error,
        },
        "qdrant": {
            "url": config.QDRANT_URL,
            "status": runtime.qdrant_status,
            "error": runtime.qdrant_error,
        },
        "rag": "ready" if rag_ready else "not_ready",
    }
