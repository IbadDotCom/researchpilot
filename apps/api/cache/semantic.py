
from __future__ import annotations

import json
import math
import sqlite3
import time
from pathlib import Path
from typing import Any

from apps.api.config import settings
from pipelines.ingestion.embedder import Embedder


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class SemanticCache:
    """Cache verified LLM answers keyed by semantic similarity of queries."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path or settings.data_dir / "semantic_cache.sqlite")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.embedder = Embedder()
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS query_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query TEXT NOT NULL,
                    embedding TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    citations TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL,
                    ttl_seconds INTEGER NOT NULL
                )
                """
            )
            conn.commit()

    def get(
        self,
        query: str,
        *,
        threshold: float | None = None,
    ) -> dict[str, Any] | None:
        """Return cached answer if a similar, non-expired query exists."""
        threshold = threshold or settings.semantic_cache_threshold
        now = time.time()

        query_embedding = self.embedder.embed_query(query)

        best: dict[str, Any] | None = None
        best_score = threshold

        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT answer, citations, created_at, ttl_seconds, embedding FROM query_cache"
            ).fetchall()

        for answer, citations_json, created_at, ttl, embedding_json in rows:
            if now - created_at > ttl:
                continue

            try:
                cached_embedding = json.loads(embedding_json)
            except (json.JSONDecodeError, TypeError):
                continue

            score = _cosine_similarity(query_embedding, cached_embedding)
            if score >= best_score:
                best_score = score
                best = {
                    "answer": answer,
                    "citations": json.loads(citations_json) if citations_json else [],
                    "similarity": score,
                    "cache_hit": True,
                }

        return best

    def set(
        self,
        query: str,
        answer: str,
        citations: list[dict[str, Any]],
        *,
        ttl_seconds: int | None = None,
    ) -> None:
        """Store a verified answer in the cache."""
        ttl = ttl_seconds or settings.semantic_cache_ttl_seconds
        embedding = self.embedder.embed_query(query)

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO query_cache (
                    query, embedding, answer, citations, created_at, ttl_seconds
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """,
                (
                    query,
                    json.dumps(embedding),
                    answer,
                    json.dumps(citations),
                    time.time(),
                    ttl,
                ),
            )
            conn.commit()

    def clear(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM query_cache")
            conn.commit()

    def count(self) -> int:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT COUNT(*) FROM query_cache").fetchone()
        return int(row[0]) if row else 0

