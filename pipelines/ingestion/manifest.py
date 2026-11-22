from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from apps.api.config import settings

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = settings.data_dir / "ingest_manifest.db"

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS papers (
    arxiv_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'pending',
    pdf_path TEXT,
    pdf_sha256 TEXT,
    pages INTEGER,
    chunks INTEGER,
    pipeline_version TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

_VALID_STATUSES = {
    "pending",
    "downloading",
    "parsing",
    "chunking",
    "embedding",
    "upserting",
    "done",
    "failed",
}


class IngestionManifest:
    """Track ingestion status for each paper in a SQLite file."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        with self._connect() as connection:
            connection.execute(_CREATE_TABLE)
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_status ON papers(status)"
            )
            connection.commit()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------
    def upsert(self, arxiv_id: str, **fields: Any) -> None:
        """Insert or update a paper row."""
        allowed = {
            "status",
            "pdf_path",
            "pdf_sha256",
            "pages",
            "chunks",
            "pipeline_version",
            "error",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Unknown manifest fields: {sorted(unknown)}")

        if "status" in fields and fields["status"] not in _VALID_STATUSES:
            raise ValueError(f"Invalid status: {fields['status']!r}")

        now = self._now()

        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM papers WHERE arxiv_id = ?",
                (arxiv_id,),
            ).fetchone()

            if row is None:
                connection.execute(
                    """
                    INSERT INTO papers (
                        arxiv_id, status, pdf_path, pdf_sha256, pages, chunks,
                        pipeline_version, error, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        arxiv_id,
                        fields.get("status", "pending"),
                        fields.get("pdf_path"),
                        fields.get("pdf_sha256"),
                        fields.get("pages", 0),
                        fields.get("chunks", 0),
                        fields.get("pipeline_version"),
                        fields.get("error"),
                        now,
                        now,
                    ),
                )
            else:
                sets = []
                params: list[Any] = []
                for key in (
                    "status",
                    "pdf_path",
                    "pdf_sha256",
                    "pages",
                    "chunks",
                    "pipeline_version",
                    "error",
                ):
                    if key in fields:
                        sets.append(f"{key} = ?")
                        params.append(fields[key])

                sets.append("updated_at = ?")
                params.append(now)
                params.append(arxiv_id)

                connection.execute(
                    f"UPDATE papers SET {', '.join(sets)} WHERE arxiv_id = ?",
                    params,
                )

            connection.commit()

    def mark_status(self, arxiv_id: str, status: str, **fields: Any) -> None:
        if status not in _VALID_STATUSES:
            raise ValueError(f"Invalid status: {status!r}")
        self.upsert(arxiv_id, status=status, **fields)

    def mark_done(
        self,
        arxiv_id: str,
        *,
        pdf_sha256: str = "",
        pages: int = 0,
        chunks: int = 0,
        pipeline_version: str = "",
    ) -> None:
        self.upsert(
            arxiv_id,
            status="done",
            pdf_sha256=pdf_sha256,
            pages=pages,
            chunks=chunks,
            pipeline_version=pipeline_version,
            error=None,
        )

    def mark_failed(self, arxiv_id: str, error: Any) -> None:
        self.upsert(arxiv_id, status="failed", error=str(error))

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------
    def get(self, arxiv_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM papers WHERE arxiv_id = ?",
                (arxiv_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def is_done(self, arxiv_id: str) -> bool:
        row = self.get(arxiv_id)
        return row is not None and row["status"] == "done"

    def pending_ids(self, arxiv_ids: list[str]) -> list[str]:
        if not arxiv_ids:
            return []

        with self._connect() as connection:
            placeholders = ", ".join("?" for _ in arxiv_ids)
            rows = connection.execute(
                f"SELECT arxiv_id FROM papers "
                f"WHERE arxiv_id IN ({placeholders}) AND status = 'done'",
                arxiv_ids,
            ).fetchall()

        done = {row["arxiv_id"] for row in rows}
        return [arxiv_id for arxiv_id in arxiv_ids if arxiv_id not in done]

    def failed_ids(self) -> list[str]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT arxiv_id FROM papers WHERE status = 'failed'"
            ).fetchall()
        return [row["arxiv_id"] for row in rows]

    def list_by_status(self, status: str) -> list[dict[str, Any]]:
        if status not in _VALID_STATUSES:
            raise ValueError(f"Invalid status: {status!r}")

        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM papers WHERE status = ? ORDER BY updated_at",
                (status,),
            ).fetchall()
        return [dict(row) for row in rows]

    def summary(self) -> dict[str, int]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT status, COUNT(*) AS total FROM papers GROUP BY status"
            ).fetchall()
        return {row["status"]: row["total"] for row in rows}

    # ------------------------------------------------------------------
    # Maintenance
    # ------------------------------------------------------------------
    def reset_failed(self) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE papers SET status = 'pending', error = NULL "
                "WHERE status = 'failed'"
            )
            connection.commit()

    def delete(self, arxiv_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM papers WHERE arxiv_id = ?",
                (arxiv_id,),
            )
            connection.commit()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

