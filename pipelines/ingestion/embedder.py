from __future__ import annotations

import logging
import os
from typing import Any, cast

import torch
from sentence_transformers import SentenceTransformer

from apps.api.config import settings

logger = logging.getLogger(__name__)

# One loaded model per (model name, device). Loading is expensive, so reuse it.
_MODEL_CACHE: dict[tuple[str, str], SentenceTransformer] = {}

# BGE models expect this prefix for *queries*, not for documents.
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder:
    """Embed chunks and queries with a cached sentence-transformers model."""

    def __init__(
        self,
        model_name: str | None = None,
        batch_size: int | None = None,
        *,
        device: str = "cpu",
        normalize: bool = True,
        show_progress: bool = False,
        threads: int | None = None,
        query_prefix: str | None = None,
    ) -> None:
        self.model_name = model_name or settings.embedding_model
        self.batch_size = batch_size or settings.embedding_batch_size
        self.expected_dim = settings.embedding_dim
        self.device = device
        self.normalize = normalize
        self.show_progress = show_progress
        self.threads = threads or max(1, (os.cpu_count() or 4) // 2)

        if query_prefix is None:
            query_prefix = (
                BGE_QUERY_PREFIX
                if "bge" in self.model_name.lower()
                else ""
            )
        self.query_prefix = query_prefix

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @property
    def model(self) -> SentenceTransformer:
        return self._get_model()

    def embed(self, chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Attach an embedding to each chunk and return the same list."""
        if not chunks:
            return chunks

        texts = [chunk["text"] for chunk in chunks]
        embeddings = self.embed_texts(texts)

        for chunk, embedding in zip(chunks, embeddings, strict=False):
            chunk["embedding"] = embedding
            metadata = chunk.setdefault("metadata", {})
            metadata["embedding_model"] = self.model_name
            metadata["embedding_dim"] = self.expected_dim

        logger.info("Embedded %d chunks with %s", len(chunks), self.model_name)
        return chunks

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of texts and validate the output shape."""
        if not texts:
            return []

        model = self._get_model()
        matrix = model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=self.normalize,
            show_progress_bar=self.show_progress,
            convert_to_numpy=True,
        )

        if matrix.ndim != 2 or matrix.shape[1] != self.expected_dim:
            raise ValueError(
                "Embedding dimension mismatch: "
                f"model produced {matrix.shape}, expected {self.expected_dim}. "
                "Check EMBEDDING_MODEL and EMBEDDING_DIM in .env."
            )

        return cast(list[list[float]], matrix.tolist())

    def embed_query(self, query: str) -> list[float]:
        """Embed a search query with the model's query prefix."""
        text = f"{self.query_prefix}{query}".strip()
        return self.embed_texts([text])[0]

    def count_tokens(self, text: str) -> int:
        """Approximate token count using the model tokenizer."""
        return len(self.model.tokenizer.encode(text, add_special_tokens=False))

    # ------------------------------------------------------------------
    # Model loading
    # ------------------------------------------------------------------
    def _get_model(self) -> SentenceTransformer:
        key = (self.model_name, self.device)
        cached = _MODEL_CACHE.get(key)
        if cached is not None:
            return cached

        logger.info(
            "Loading embedding model %s on %s", self.model_name, self.device
        )
        torch.set_num_threads(self.threads)
        model = SentenceTransformer(self.model_name, device=self.device)

        actual_dim = model.get_sentence_embedding_dimension()
        if actual_dim is not None and actual_dim != self.expected_dim:
            raise ValueError(
                f"Model {self.model_name} produces {actual_dim}-dim vectors, "
                f"but EMBEDDING_DIM is {self.expected_dim}. "
                "Update .env and recreate the Qdrant collection."
            )

        _MODEL_CACHE[key] = model
        return model

