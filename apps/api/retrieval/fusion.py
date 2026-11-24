from __future__ import annotations

import hashlib
from typing import Any

from apps.api.retrieval.types import RetrievedChunk


def _merge_key(chunk: RetrievedChunk) -> str:
    """Stable key for deduplicating chunks across retrieval lists."""
    normalized = " ".join(chunk.text.split())
    return hashlib.md5(normalized.encode("utf-8")).hexdigest()


def _merge_metadata(base: RetrievedChunk, other: RetrievedChunk) -> None:
    """Fill missing fields on base from other."""
    if not base.title and other.title:
        base.title = other.title
    if not base.authors and other.authors:
        base.authors = other.authors
    if not base.year and other.year:
        base.year = other.year
    if not base.section and other.section:
        base.section = other.section
    if not base.section_path and other.section_path:
        base.section_path = other.section_path
    if not base.page_start and other.page_start:
        base.page_start = other.page_start
    if not base.page_end and other.page_end:
        base.page_end = other.page_end
    if not base.chunk_hash and other.chunk_hash:
        base.chunk_hash = other.chunk_hash
    if not base.token_count and other.token_count:
        base.token_count = other.token_count
    if not base.qdrant_id and other.qdrant_id:
        base.qdrant_id = other.qdrant_id


def reciprocal_rank_fusion(
    dense: list[RetrievedChunk],
    sparse: list[RetrievedChunk],
    *,
    k: int = 60,
    limit: int | None = None,
) -> list[RetrievedChunk]:
    """Merge two ranked lists using Reciprocal Rank Fusion."""
    scores: dict[str, float] = {}
    chunks: dict[str, RetrievedChunk] = {}

    for rank, chunk in enumerate(dense, start=1):
        key = _merge_key(chunk)
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
        chunks[key] = chunk

    for rank, chunk in enumerate(sparse, start=1):
        key = _merge_key(chunk)
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
        if key not in chunks:
            chunks[key] = chunk
        else:
            _merge_metadata(chunks[key], chunk)

    merged = sorted(chunks.values(), key=lambda c: scores[_merge_key(c)], reverse=True)
    for chunk in merged:
        chunk.score = scores[_merge_key(chunk)]

    if limit is not None:
        merged = merged[:limit]
    return merged
