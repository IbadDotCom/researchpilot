from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from apps.api.config import settings

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chunk_id UNINDEXED,
    paper_id UNINDEXED,
    title,
    section,
    section_path,
    text,
    year UNINDEXED,
    page_start UNINDEXED,
    page_end UNINDEXED,
    tokenize='porter unicode61'
);
"""

_DEFAULT_DB_PATH = settings.indexes_dir / "bm25.sqlite"


def _sanitize_query(query: str) -> str:
    """Strip FTS5 operators so user input cannot break the query."""
    return " ".join(re.findall(r"\w+", query or "", flags=re.UNICODE))


class BM25Index:
    """Sparse (BM25) index backed by SQLite FTS5."""

    def __init__(self, db_path: str | Path = _DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        with self._connect() as connection:
            connection.execute(_SCHEMA)
            connection.commit()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.db_path)
        try:
            yield connection
        finally:
            connection.close()

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------
    def upsert_chunks(self, chunks: list[dict[str, Any]]) -> int:
        """Insert chunks, replacing any existing rows for the same papers."""
        if not chunks:
            return 0

        paper_ids = {
            str(chunk.get("metadata", {}).get("paper_id", "")).strip()
            for chunk in chunks
        }
        paper_ids.discard("")

        with self._connect() as connection:
            for paper_id in paper_ids:
                connection.execute(
                    "DELETE FROM chunks_fts WHERE paper_id = ?",
                    (paper_id,),
                )

            for chunk in chunks:
                metadata = chunk.get("metadata") or {}
                text = chunk.get("text") or ""
                if not text.strip():
                    continue

                paper_id = str(metadata.get("paper_id", "")).strip()
                if not paper_id:
                    continue

                chunk_id = str(metadata.get("chunk_hash") or "").strip()
                if not chunk_id:
                    chunk_id = hashlib.sha256(text.encode("utf-8")).hexdigest()
                chunk_id = f"{paper_id}::{chunk_id}"

                year = metadata.get("year", 0)
                try:
                    year = int(str(year)[:4])
                except (TypeError, ValueError):
                    year = 0

                connection.execute(
                    """
                    INSERT INTO chunks_fts (
                        chunk_id, paper_id, title, section, section_path,
                        text, year, page_start, page_end
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        chunk_id,
                        paper_id,
                        metadata.get("title") or "",
                        metadata.get("section") or "",
                        metadata.get("section_path") or "",
                        text,
                        year,
                        int(metadata.get("page_start", metadata.get("page", 0)) or 0),
                        int(metadata.get("page_end", metadata.get("page", 0)) or 0),
                    ),
                )

            connection.commit()

        logger.info("Upserted %d chunks into BM25 index", len(chunks))
        return len(chunks)

    def delete_paper(self, paper_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM chunks_fts WHERE paper_id = ?",
                (paper_id,),
            )
            connection.commit()

    def reset(self) -> None:
        """Drop and recreate the index."""
        with self._connect() as connection:
            connection.execute("DROP TABLE IF EXISTS chunks_fts")
            connection.execute(_SCHEMA)
            connection.commit()

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------
    def search(
        self,
        query: str,
        *,
        paper_id: str | None = None,
        section: str | None = None,
        year_min: int | None = None,
        year_max: int | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Search the index with BM25 ranking (lower score = more relevant)."""
        query = _sanitize_query(query)
        if not query:
            return []

        conditions = ["chunks_fts MATCH ?"]
        params: list[Any] = [query]

        if paper_id:
            conditions.append("paper_id = ?")
            params.append(paper_id)
        if section:
            conditions.append("section = ?")
            params.append(section)
        if year_min is not None:
            conditions.append("year >= ?")
            params.append(int(year_min))
        if year_max is not None:
            conditions.append("year <= ?")
            params.append(int(year_max))

        params.append(limit)

        sql = f"""
            SELECT
                chunk_id, paper_id, title, section, section_path,
                text, year, page_start, page_end,
                bm25(chunks_fts) AS score
            FROM chunks_fts
            WHERE {' AND '.join(conditions)}
            ORDER BY score ASC
            LIMIT ?
        """

        with self._connect() as connection:
            rows = connection.execute(sql, params).fetchall()

        results: list[dict[str, Any]] = []
        for rank, row in enumerate(rows, start=1):
            results.append(
                {
                    "chunk_id": row[0],
                    "paper_id": row[1],
                    "title": row[2],
                    "section": row[3],
                    "section_path": row[4],
                    "text": row[5],
                    "year": row[6],
                    "page_start": row[7],
                    "page_end": row[8],
                    "score": float(row[9]),
                    "rank": rank,
                }
            )

        return results

    def count(self) -> int:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) FROM chunks_fts"
            ).fetchone()
        return int(row[0]) if row else 0

    def close(self) -> None:
        """No persistent connection; kept for API symmetry."""
        return None

