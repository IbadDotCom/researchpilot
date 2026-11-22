from __future__ import annotations

from typing import Any

from apps.api.retrieval.qdrant import dense_search
from apps.api.retrieval.types import RetrievedChunk


def retrieve_dense(
    query: str,
    *,
    top_k: int = 5,
    filters: dict[str, Any] | None = None,
) -> list[RetrievedChunk]:
    """Dense retrieval entry point."""
    return dense_search(query, limit=top_k, filters=filters)

