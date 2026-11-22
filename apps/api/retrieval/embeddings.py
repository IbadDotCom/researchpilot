from __future__ import annotations

from pipelines.ingestion.embedder import Embedder

_embedder = None


def get_embedder() -> Embedder:
    """Return a cached Embedder instance."""
    global _embedder
    if _embedder is None:
        _embedder = Embedder()
    return _embedder


def embed_query(query: str) -> list[float]:
    """Embed a search query with the model's query prefix."""
    return get_embedder().embed_query(query)

