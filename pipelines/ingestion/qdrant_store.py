from __future__ import annotations

import hashlib
import logging
import uuid
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from apps.api.config import settings

logger = logging.getLogger(__name__)


class QdrantStore:
    """Create collections, upsert chunks, and replace stale paper chunks."""

    PAYLOAD_INDEXES = {
        "paper_id": PayloadSchemaType.KEYWORD,
        "year": PayloadSchemaType.INTEGER,
        "section": PayloadSchemaType.KEYWORD,
        "authors": PayloadSchemaType.KEYWORD,
        "embedding_model": PayloadSchemaType.KEYWORD,
    }

    def __init__(
        self,
        url: str | None = None,
        collection_name: str | None = None,
        vector_size: int | None = None,
        batch_size: int = 100,
    ) -> None:
        self.url = url or settings.qdrant_url
        self.collection_name = collection_name or settings.qdrant_collection
        self.vector_size = vector_size
        self.batch_size = batch_size
        self.client = QdrantClient(url=self.url)

    # ------------------------------------------------------------------
    # Collection lifecycle
    # ------------------------------------------------------------------
    def create_collection(
        self,
        vector_size: int | None = None,
        *,
        recreate: bool = False,
    ) -> None:
        if vector_size is not None:
            self.vector_size = vector_size
        self.ensure_collection(recreate=recreate)

    def ensure_collection(self, *, recreate: bool = False) -> None:
        exists = self.client.collection_exists(self.collection_name)

        if exists and recreate:
            logger.info("Recreating collection %s", self.collection_name)
            self.client.delete_collection(self.collection_name)
            exists = False

        if not exists:
            size = self.vector_size or settings.embedding_dim
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=size,
                    distance=Distance.COSINE,
                ),
            )
            self.vector_size = size
            logger.info(
                "Created collection %s (%d dims)",
                self.collection_name,
                size,
            )
        else:
            info = self.client.get_collection(self.collection_name)
            actual_size = self._vector_size(info)

            if self.vector_size is None:
                self.vector_size = actual_size
            elif actual_size != self.vector_size:
                raise ValueError(
                    f"Collection {self.collection_name} has "
                    f"{actual_size}-dim vectors, but configuration expects "
                    f"{self.vector_size}. Recreate the collection or fix "
                    "EMBEDDING_DIM."
                )

        self._ensure_payload_indexes()

    @staticmethod
    def _vector_size(info: Any) -> int:
        vectors = info.config.params.vectors
        if isinstance(vectors, dict):
            if len(vectors) != 1:
                raise ValueError("Named vector collections are not supported")
            vectors = next(iter(vectors.values()))
        return int(vectors.size)

    def _ensure_payload_indexes(self) -> None:
        info = self.client.get_collection(self.collection_name)
        existing = set((info.payload_schema or {}).keys())

        for field_name, field_schema in self.PAYLOAD_INDEXES.items():
            if field_name in existing:
                continue
            try:
                self.client.create_payload_index(
                    collection_name=self.collection_name,
                    field_name=field_name,
                    field_schema=field_schema,
                    wait=True,
                )
                logger.info("Created payload index: %s", field_name)
            except Exception as exc:  # noqa: BLE001 - index may already exist
                logger.warning(
                    "Could not create payload index %s: %s",
                    field_name,
                    exc,
                )

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------
    def upsert_chunks(
        self,
        chunks: list[dict[str, Any]],
        *,
        replace_paper: bool = True,
    ) -> int:
        """Upsert chunks and remove stale chunks for the same papers."""
        if not chunks:
            return 0

        self.ensure_collection()

        paper_ids = {
            str(chunk.get("metadata", {}).get("paper_id", "")).strip()
            for chunk in chunks
        }
        paper_ids.discard("")

        existing_ids: set[Any] = set()
        if replace_paper:
            for paper_id in paper_ids:
                existing_ids.update(self._point_ids_for_paper(paper_id))

        points = [self._to_point(chunk) for chunk in chunks]
        new_ids = {point.id for point in points}

        for start in range(0, len(points), self.batch_size):
            batch = points[start : start + self.batch_size]
            self.client.upsert(
                collection_name=self.collection_name,
                points=batch,
                wait=True,
            )

        stale = existing_ids - new_ids
        if stale:
            self.client.delete(
                collection_name=self.collection_name,
                points_selector=list(stale),
                wait=True,
            )
            logger.info("Deleted %d stale chunks", len(stale))

        logger.info(
            "Upserted %d chunks into %s",
            len(points),
            self.collection_name,
        )
        return len(points)

    def delete_paper(self, paper_id: str) -> None:
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=FilterSelector(
                filter=Filter(
                    must=[
                        FieldCondition(
                            key="paper_id",
                            match=MatchValue(value=paper_id),
                        )
                    ]
                )
            ),
            wait=True,
        )

    def _point_ids_for_paper(self, paper_id: str) -> set[Any]:
        records, _ = self.client.scroll(
            collection_name=self.collection_name,
            scroll_filter=Filter(
                must=[
                    FieldCondition(
                        key="paper_id",
                        match=MatchValue(value=paper_id),
                    )
                ]
            ),
            limit=10_000,
            with_payload=False,
            with_vectors=False,
        )
        return {record.id for record in records}

    def _to_point(self, chunk: dict[str, Any]) -> PointStruct:
        metadata = chunk.get("metadata") or {}
        text = chunk.get("text") or ""
        if not text:
            raise ValueError("Chunk has no text")

        paper_id = str(metadata.get("paper_id", "")).strip()
        if not paper_id:
            raise ValueError("Chunk metadata has no paper_id")

        embedding = chunk.get("embedding")
        if embedding is None:
            raise ValueError(f"Chunk {paper_id} has no embedding")

        vector = list(embedding)
        if self.vector_size is not None and len(vector) != self.vector_size:
            raise ValueError(
                f"Chunk {paper_id} has a {len(vector)}-dim vector, "
                f"collection expects {self.vector_size}"
            )

        chunk_hash = str(metadata.get("chunk_hash") or "").strip()
        if not chunk_hash:
            chunk_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()

        point_id = uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"{paper_id}:{chunk_hash}",
        )

        authors: list[str] = []
        for author in metadata.get("authors", []) or []:
            if isinstance(author, dict):
                authors.append(str(author.get("name", "")))
            else:
                authors.append(str(author))
        authors = [author for author in authors if author]

        payload = {
            "text": text,
            "paper_id": paper_id,
            "title": metadata.get("title") or "",
            "authors": authors,
            "year": self._year(metadata.get("year")),
            "section": metadata.get("section") or "",
            "section_path": metadata.get("section_path") or "",
            "page": int(metadata.get("page", metadata.get("page_start", 0)) or 0),
            "page_start": int(metadata.get("page_start", 0) or 0),
            "page_end": int(metadata.get("page_end", 0) or 0),
            "chunk_index": int(metadata.get("chunk_index", 0) or 0),
            "chunk_hash": chunk_hash,
            "token_count": int(metadata.get("token_count", 0) or 0),
            "char_count": int(metadata.get("char_count", len(text)) or len(text)),
            "embedding_model": metadata.get("embedding_model") or "",
        }

        return PointStruct(id=point_id, vector=vector, payload=payload)

    @staticmethod
    def _year(value: Any) -> int:
        try:
            return int(str(value)[:4])
        except (TypeError, ValueError):
            return 0

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------
    def count_points(self) -> int:
        return int(self.client.count(self.collection_name, exact=True).count)

    def get_collection_info(self):
        return self.client.get_collection(self.collection_name)

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------
    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> "QdrantStore":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

