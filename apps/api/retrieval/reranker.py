from __future__ import annotations

import logging
import os
from typing import cast

import torch
from sentence_transformers import CrossEncoder

from apps.api.config import settings
from apps.api.retrieval.types import RetrievedChunk

logger = logging.getLogger(__name__)

_MODEL_CACHE: dict[str, CrossEncoder] = {}
_RERANKER: Reranker | None = None


class Reranker:
    """Rerank candidate chunks with a cross-encoder."""

    def __init__(
        self,
        model_name: str | None = None,
        *,
        device: str = "cpu",
        batch_size: int = 32,
        threads: int | None = None,
    ) -> None:
        self.model_name = model_name or settings.reranker_model
        self.device = device
        self.batch_size = batch_size
        self.threads = threads or max(1, (os.cpu_count() or 4) // 2)

    @property
    def model(self) -> CrossEncoder:
        return cast(CrossEncoder, self._get_model())

    @property
    def _get_model(self) -> CrossEncoder:
        cached = _MODEL_CACHE.get(self.model_name)
        if cached is not None:
            return cached

        logger.info("Loading reranker %s on %s", self.model_name, self.device)
        torch.set_num_threads(self.threads)
        model = CrossEncoder(self.model_name, device=self.device)
        _MODEL_CACHE[self.model_name] = model
        return cast(CrossEncoder, model)

    def rerank(
        self,
        query: str,
        chunks: list[RetrievedChunk],
        *,
        top_k: int = 5,
        max_per_paper: int = 2,
    ) -> list[RetrievedChunk]:
        """Score chunks with the cross-encoder and return the top-k."""
        if not chunks:
            return []

        pairs = [(query, chunk.text) for chunk in chunks]
        scores = self.model.predict(
            pairs,
            batch_size=self.batch_size,
            show_progress_bar=False,
        )

        for chunk, score in zip(chunks, scores, strict=False):
            chunk.score = float(score)

        ordered = sorted(chunks, key=lambda chunk: chunk.score, reverse=True)

        # Diversity cap: max N chunks per paper.
        selected: list[RetrievedChunk] = []
        per_paper: dict[str, int] = {}

        for chunk in ordered:
            count = per_paper.get(chunk.paper_id, 0)
            if count >= max_per_paper:
                continue
            selected.append(chunk)
            per_paper[chunk.paper_id] = count + 1
            if len(selected) >= top_k:
                break

        return selected


def get_reranker() -> Reranker:
    """Return a cached Reranker instance."""
    global _RERANKER
    if _RERANKER is None:
        _RERANKER = Reranker()
    return _RERANKER
