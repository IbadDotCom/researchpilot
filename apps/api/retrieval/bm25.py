from __future__ import annotations

from typing import Any

from apps.api.retrieval.types import RetrievedChunk
from pipelines.ingestion.bm25_index import BM25Index


def bm25_search(
    query: str,
    *,
    limit: int = 20,
    filters: dict[str, Any] | None = None,
) -> list[RetrievedChunk]:
    """Run BM25 sparse search and return typed chunks."""
    filters = filters or {}
    index = BM25Index()

    hits = index.search(
        query,
        paper_id=filters.get("paper_id"),
        section=filters.get("section"),
        year_min=filters.get("year_min"),
        year_max=filters.get("year_max"),
        limit=limit,
    )

    chunks: list[RetrievedChunk] = []
    for hit in hits:
        # BM25 score is negative (lower = better). Negate so higher = better.
        chunks.append(
            RetrievedChunk(
                text=hit["text"],
                score=-float(hit["score"]),
                paper_id=hit["paper_id"],
                title=hit["title"],
                section=hit["section"],
                section_path=hit["section_path"],
                page_start=hit["page_start"],
                page_end=hit["page_end"],
                year=hit["year"],
            )
        )

    index.close()
    return chunks
