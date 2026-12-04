"""Start-up checks: the service refuses to start without its token, LLM, Qdrant or embedder."""

import asyncio
import sys

from . import auth, config
from .llm import ollama
from .logs import logger
from .runtime import connect_qdrant, load_embedding_model

SEP = "=" * 60


def _banner(label: str, ok: bool, detail: str = "") -> None:
    icon = "✅" if ok else "❌"
    status = "OK" if ok else "FAILED"
    msg = f"{icon}  [{status}] {label}"
    if detail:
        msg += f"  →  {detail}"
    (logger.info if ok else logger.error)(msg)


async def run_preflight() -> None:
    """Check every dependency, creating the Qdrant client and embedder; exit on failure."""
    logger.info(SEP)
    logger.info("🚀  UniSubmit AI Service — startup pre-flight checks")
    logger.info(SEP)

    failures: list[str] = []

    # 0. Service token (CRITICAL): without it every protected route answers 503.
    token_ok = auth.token_ok()
    _banner(
        "Service token",
        token_ok,
        "set"
        if token_ok
        else f"AI_SERVICE_TOKEN must be at least {config.MIN_TOKEN_LENGTH} characters",
    )
    if not token_ok:
        failures.append("AI_SERVICE_TOKEN is missing or too short")

    # 1. Ollama server + model (CRITICAL)
    ollama_ok, ollama_detail = await ollama.check_ollama()
    _banner("Ollama LLM", ollama_ok, ollama_detail)
    if not ollama_ok:
        failures.append(f"Ollama: {ollama_detail}")

    # 2. Qdrant vector DB (CRITICAL)
    qdrant_ok, qdrant_detail = await asyncio.to_thread(connect_qdrant)
    _banner("Qdrant vector DB", qdrant_ok, qdrant_detail)
    if not qdrant_ok:
        failures.append(f"Qdrant: {qdrant_detail}")

    # 3. Embedding model (CRITICAL — needed for indexing/search)
    emb_ok, emb_detail = await asyncio.to_thread(load_embedding_model)
    _banner(f"Embedding model ({config.EMBEDDING_MODEL_NAME})", emb_ok, emb_detail)
    if not emb_ok:
        failures.append(f"Embedding: {emb_detail}")

    logger.info(SEP)
    if failures:
        logger.error("🔴  PRE-FLIGHT FAILED — the following services are unavailable:")
        for f in failures:
            logger.error("    •  %s", f)
        logger.error("Shutting down. Fix the issues above and restart the service.")
        logger.info(SEP)
        # Give the logger a moment to flush before exiting
        await asyncio.sleep(0.2)
        sys.exit(1)
    logger.info("🟢  All pre-flight checks passed — service is ready to serve.")
    logger.info(SEP)
