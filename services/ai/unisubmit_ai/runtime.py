"""The embedding model and Qdrant client, created once at start-up (P6.3)."""

import threading
from dataclasses import dataclass, field
from typing import Any

from qdrant_client import QdrantClient

from . import config


@dataclass
class Runtime:
    # FlagEmbedding's BGEM3FlagModel; the library has no type information.
    embedding_model: Any = None
    embedding_status: str = "not_loaded"
    embedding_error: str | None = None
    # Encoding runs in worker threads (DEF-033); one encode at a time.
    embedding_lock: threading.Lock = field(default_factory=threading.Lock)
    qdrant_client: QdrantClient | None = None
    qdrant_status: str = "not_loaded"
    qdrant_error: str | None = None


runtime = Runtime()


def embedding_device() -> str | None:
    """The device the embedding model actually runs on, as FlagEmbedding resolved it."""
    if runtime.embedding_model is None:
        return config.EMBEDDING_DEVICE
    devices = getattr(runtime.embedding_model, "target_devices", None) or [config.EMBEDDING_DEVICE]
    return ", ".join(str(d) for d in devices if d) or None


def load_embedding_model() -> tuple[bool, str]:
    """Load the embedding model (heavy: runs once at start-up, in a thread)."""
    try:
        from FlagEmbedding import BGEM3FlagModel  # noqa: PLC0415 - heavy; loaded on start-up only

        runtime.embedding_status = "loading"
        runtime.embedding_model = BGEM3FlagModel(
            config.EMBEDDING_MODEL_NAME, use_fp16=True, devices=config.EMBEDDING_DEVICE
        )
        runtime.embedding_status = "ready"
        runtime.embedding_error = None
        return True, f"model='{config.EMBEDDING_MODEL_NAME}'  device={embedding_device()}"
    except Exception as exc:  # noqa: BLE001 - reported by the pre-flight banner
        runtime.embedding_status = "error"
        runtime.embedding_error = str(exc)
        return False, str(exc)


def connect_qdrant() -> tuple[bool, str]:
    """Connect to Qdrant and list its collections (blocking: run in a thread)."""
    try:
        client = QdrantClient(url=config.QDRANT_URL, api_key=config.QDRANT_API_KEY)
        info = client.info()
        client.get_collections()
    except Exception as exc:  # noqa: BLE001 - reported by the pre-flight banner
        runtime.qdrant_status = "error"
        runtime.qdrant_error = str(exc)
        return False, str(exc)
    runtime.qdrant_client = client
    runtime.qdrant_status = "ready"
    runtime.qdrant_error = None
    return True, f"server={info.version}  url={config.QDRANT_URL}"
