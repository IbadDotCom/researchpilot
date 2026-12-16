from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from apps.api.config import settings
from pipelines.ingestion.arxiv_client import ArxivClient, normalize_arxiv_id
from pipelines.ingestion.bm25_index import BM25Index
from pipelines.ingestion.chunker import TextChunker
from pipelines.ingestion.embedder import Embedder
from pipelines.ingestion.manifest import IngestionManifest
from pipelines.ingestion.parser import PaperParser
from pipelines.ingestion.qdrant_store import QdrantStore

logger = logging.getLogger(__name__)


class IngestionPipeline:
    """Ingest one or many papers with resume and per-paper error isolation."""

    def __init__(
        self,
        *,
        papers_dir: Path | None = None,
        manifest: IngestionManifest | None = None,
        qdrant_store: QdrantStore | None = None,
        bm25_index: BM25Index | None = None,
        parser: PaperParser | None = None,
        chunker: TextChunker | None = None,
        embedder: Embedder | None = None,
        arxiv_client: ArxivClient | None = None,
        pipeline_version: str = "v2",
    ) -> None:
        self.papers_dir = Path(papers_dir or settings.papers_dir)
        self.manifest = manifest or IngestionManifest()
        self.qdrant_store = qdrant_store or QdrantStore()
        self.bm25_index = bm25_index or BM25Index()
        self.parser = parser or PaperParser()
        self.chunker = chunker or TextChunker()
        self.embedder = embedder or Embedder()
        self.arxiv_client = arxiv_client or ArxivClient(self.papers_dir)
        self.pipeline_version = pipeline_version

    def __enter__(self) -> IngestionPipeline:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        self.arxiv_client.close()
        self.qdrant_store.close()

    # ------------------------------------------------------------------
    # Single paper
    # ------------------------------------------------------------------
    def ingest_paper(
        self,
        arxiv_id: str,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        normalized = self._normalize_id(arxiv_id)
        if normalized is None:
            return {
                "arxiv_id": arxiv_id,
                "status": "failed",
                "error": "invalid arXiv ID",
            }

        if not force and self.manifest.is_done(normalized):
            logger.info("%s already done; skipping", normalized)
            return {"arxiv_id": normalized, "status": "skipped"}

        try:
            self.manifest.mark_status(normalized, "downloading")

            metadata_map = self.arxiv_client.fetch_metadata([normalized])
            if normalized not in metadata_map:
                raise LookupError(f"No metadata returned for {normalized}")

            metadata = metadata_map[normalized]
            metadata = self.arxiv_client.download_pdf(metadata)

            self.manifest.mark_status(
                normalized,
                "parsing",
                pdf_path=metadata.pdf_path,
            )
            parsed = self.parser.parse(
                metadata.pdf_path,
                normalized,
                metadata.to_dict(),
            )

            self.manifest.mark_status(
                normalized,
                "chunking",
                pages=parsed["total_pages"],
            )
            chunks = self.chunker.chunk(parsed)
            if not chunks:
                raise ValueError("Chunker produced no chunks")

            self.manifest.mark_status(normalized, "embedding")
            chunks = self.embedder.embed(chunks)

            self.manifest.mark_status(normalized, "upserting")
            self.qdrant_store.upsert_chunks(chunks)
            self.bm25_index.upsert_chunks(chunks)

            self.manifest.mark_done(
                normalized,
                pdf_sha256=metadata.pdf_sha256,
                pages=parsed["total_pages"],
                chunks=len(chunks),
                pipeline_version=self.pipeline_version,
            )

            logger.info(
                "Ingested %s: %d chunks, %d pages",
                normalized,
                len(chunks),
                parsed["total_pages"],
            )
            return {
                "arxiv_id": normalized,
                "status": "done",
                "chunks": len(chunks),
                "pages": parsed["total_pages"],
            }

        except Exception as exc:  # noqa: BLE001 - per-paper isolation
            logger.exception("Ingestion failed for %s", normalized)
            self.manifest.mark_failed(normalized, exc)
            return {
                "arxiv_id": normalized,
                "status": "failed",
                "error": str(exc),
            }

    # ------------------------------------------------------------------
    # Batch
    # ------------------------------------------------------------------
    def ingest_many(
        self,
        arxiv_ids: list[str],
        *,
        skip_done: bool = True,
        force: bool = False,
    ) -> list[dict[str, Any]]:
        normalized = [
            str(item)
            for item in dict.fromkeys(self._normalize_id(item) for item in arxiv_ids)
            if item is not None
        ]
        ids = normalized

        if skip_done:
            ids = self.manifest.pending_ids(ids)

        results: list[dict[str, Any]] = []
        total = len(ids)

        for index, arxiv_id in enumerate(ids, start=1):
            logger.info("[%d/%d] %s", index, total, arxiv_id)
            results.append(self.ingest_paper(arxiv_id, force=force))

        done = sum(1 for result in results if result["status"] == "done")
        failed = sum(1 for result in results if result["status"] == "failed")
        skipped = sum(1 for result in results if result["status"] == "skipped")
        logger.info(
            "Ingestion finished: %d done, %d failed, %d skipped",
            done,
            failed,
            skipped,
        )
        return results

    def reindex_paper(self, arxiv_id: str) -> dict[str, Any]:
        """Force re-ingestion of a paper (ignores manifest status)."""
        return self.ingest_paper(arxiv_id, force=True)

    @staticmethod
    def _normalize_id(value: str) -> str | None:
        try:
            return normalize_arxiv_id(value)
        except ValueError:
            return None

