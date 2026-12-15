from __future__ import annotations

from typing import Any

from qdrant_client.models import (
    FieldCondition,
    Filter,
    MatchValue,
    Range,
)

from apps.api.retrieval.embeddings import embed_query
from apps.api.retrieval.types import RetrievedChunk
from pipelines.ingestion.qdrant_store import QdrantStore
from apps.api.observability.tracing import observe


def _build_filter(filters: dict[str, Any] | None) -> Filter | None:
    """Convert a simple filter dict into a Qdrant Filter."""
    if not filters:
        return None

    conditions: list = []

    if filters.get("paper_id"):
        conditions.append(
            FieldCondition(
                key="paper_id",
                match=MatchValue(value=filters["paper_id"]),
            )
        )

    if filters.get("section"):
        conditions.append(
            FieldCondition(
                key="section",
                match=MatchValue(value=filters["section"]),
            )
        )

    year_range = Range()
    has_year = False
    if filters.get("year_min") is not None:
        year_range.gte = int(filters["year_min"])
        has_year = True
    if filters.get("year_max") is not None:
        year_range.lte = int(filters["year_max"])
        has_year = True
    if has_year:
        conditions.append(FieldCondition(key="year", range=year_range))

    if not conditions:
        return None
    return Filter(must=conditions)

@observe(name="dense_search", capture_input=True)
def dense_search(
    query: str,
    *,
    limit: int = 20,
    filters: dict[str, Any] | None = None,
) -> list[RetrievedChunk]:
    """Run cosine similarity search against Qdrant."""
    store = QdrantStore()
    vector = embed_query(query)

    results = store.client.query_points(
        collection_name=store.collection_name,
        query=vector,
        limit=limit,
        query_filter=_build_filter(filters),
        with_payload=True,
    ).points

    chunks: list[RetrievedChunk] = []
    for point in results:
        payload = point.payload or {}
        chunks.append(
            RetrievedChunk(
                text=payload.get("text", "") or "",
                score=float(point.score),
                paper_id=payload.get("paper_id", "") or "",
                title=payload.get("title", "") or "",
                authors=payload.get("authors", []) or [],
                year=int(payload.get("year", 0) or 0),
                section=payload.get("section", "") or "",
                section_path=payload.get("section_path", "") or "",
                page_start=int(payload.get("page_start", 0) or 0),
                page_end=int(payload.get("page_end", 0) or 0),
                chunk_index=int(payload.get("chunk_index", 0) or 0),
                chunk_hash=payload.get("chunk_hash", "") or "",
                token_count=int(payload.get("token_count", 0) or 0),
                qdrant_id=str(point.id),
            )
        )

    store.close()
    return chunks
