from __future__ import annotations

from typing import Any

from apps.api.retrieval.bm25 import bm25_search
from apps.api.retrieval.fusion import reciprocal_rank_fusion
from apps.api.retrieval.qdrant import dense_search
from apps.api.retrieval.reranker import get_reranker
from apps.api.retrieval.types import RetrievedChunk


def retrieve_dense(
    query: str,
    *,
    top_k: int = 5,
    filters: dict[str, Any] | None = None,
) -> list[RetrievedChunk]:
    """Dense retrieval entry point."""
    return dense_search(query, limit=top_k, filters=filters)


def retrieve_hybrid(
    query: str,
    *,
    top_k: int = 5,
    filters: dict[str, Any] | None = None,
    dense_limit: int = 20,
    sparse_limit: int = 20,
    rrf_k: int = 60,
) -> list[RetrievedChunk]:
    """Hybrid retrieval: dense + BM25 fused with RRF."""
    dense = dense_search(query, limit=dense_limit, filters=filters)
    sparse = bm25_search(query, limit=sparse_limit, filters=filters)
    fused = reciprocal_rank_fusion(dense, sparse, k=rrf_k)
    return fused[:top_k]


def retrieve(
    query: str,
    *,
    top_k: int = 5,
    filters: dict[str, Any] | None = None,
    rerank: bool = True,
    dense_limit: int = 30,
    sparse_limit: int = 30,
    rrf_k: int = 60,
    max_per_paper: int = 2,
) -> list[RetrievedChunk]:
    """Full retrieval: dense + BM25 -> RRF -> optional rerank."""
    dense = dense_search(query, limit=dense_limit, filters=filters)
    sparse = bm25_search(query, limit=sparse_limit, filters=filters)
    fused = reciprocal_rank_fusion(dense, sparse, k=rrf_k)

    if not rerank:
        return fused[:top_k]

    return get_reranker().rerank(
        query,
        fused,
        top_k=top_k,
        max_per_paper=max_per_paper,
    )
