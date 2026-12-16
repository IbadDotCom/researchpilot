from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from apps.api.db.models import EvalRun
from apps.api.db.session import async_session
from evals.run_eval import load_baseline, run_eval, save_all_metrics, save_baseline

router = APIRouter()


@router.post("/evals/run")
async def run_eval_endpoint(config_name: str = "dense") -> dict[str, Any]:
    """Run evaluation for a config (dense, hybrid, rerank)."""
    if config_name not in ("dense", "hybrid", "rerank"):
        raise HTTPException(status_code=400, detail="Invalid config")

    try:
        metrics = await asyncio.to_thread(run_eval, config_name)
        await save_all_metrics(config_name, metrics)
        save_baseline(config_name, metrics)
        return {"config": config_name, "metrics": metrics}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/evals/list")
async def list_evals() -> list[dict[str, Any]]:
    """List all eval runs."""
    async with async_session() as session:
        result = await session.execute(select(EvalRun).order_by(EvalRun.created_at.desc()))
        runs = result.scalars().all()
        return [
            {
                "run_id": r.run_id,
                "config_name": r.config_name,
                "metric_name": r.metric_name,
                "metric_value": r.metric_value,
                "notes": r.notes,
                "created_at": r.created_at.isoformat(),
            }
            for r in runs
        ]


@router.get("/evals/baselines")
async def list_baselines() -> dict[str, Any]:
    """List saved baseline JSONs."""
    baselines: dict[str, Any] = {}
    for config_name in ("dense", "hybrid", "rerank"):
        baseline = load_baseline(config_name)
        if baseline:
            baselines[config_name] = baseline
    return baselines
