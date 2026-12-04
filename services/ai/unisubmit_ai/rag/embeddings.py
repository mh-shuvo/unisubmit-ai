"""Dense vectors from the BGE-M3 model loaded at start-up."""

from ..runtime import runtime


def embed_texts(texts: list[str]) -> list[list[float]]:
    """One vector per text (blocking: call it from a worker thread)."""
    if runtime.embedding_model is None or runtime.embedding_status != "ready":
        raise RuntimeError(f"Embedding model unavailable: {runtime.embedding_error}")

    with runtime.embedding_lock:
        result = runtime.embedding_model.encode(texts, batch_size=4, max_length=1024)

    vectors: list[list[float]] = result["dense_vecs"].tolist()
    return vectors
