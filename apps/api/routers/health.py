from __future__ import annotations

from fastapi import APIRouter

from pipelines.ingestion.qdrant_store import QdrantStore

router = APIRouter()


@router.get("/health")
async def health() -> dict:
    qdrant_ok = False
    count = 0
    try:
        store = QdrantStore()
        count = store.count_points()
        store.close()
        qdrant_ok = True
    except Exception:  # noqa: BLE001
        pass

    return {
        "status": "ok" if qdrant_ok else "degraded",
        "qdrant": qdrant_ok,
        "papers_indexed": count,
    }
