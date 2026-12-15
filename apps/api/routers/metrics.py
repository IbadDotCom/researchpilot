from __future__ import annotations

from fastapi import APIRouter

from apps.api.observability.metrics import get_metrics

router = APIRouter()


@router.get("/metrics/summary")
def metrics_summary() -> dict:
    return get_metrics()
