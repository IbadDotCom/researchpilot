"""Run retrieval evaluation on the mini corpus (0 tokens, deterministic)."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from apps.api.config import settings
from apps.api.db.session import async_session
from apps.api.db.models import EvalRun
from pipelines.ingestion.qdrant_store import QdrantStore
from pipelines.ingestion.bm25_index import BM25Index
from pipelines.ingestion.chunker import TextChunker
from pipelines.ingestion.embedder import Embedder
from apps.api.retrieval.pipeline import retrieve_dense, retrieve_hybrid

logger = logging.getLogger(__name__)

FIXTURES_DIR = Path("evals/fixtures")
BASELINES_DIR = Path("evals/baselines")


def _load_fixture() -> list[dict[str, Any]]:
    """Load mini corpus fixture for evaluation."""
    path = FIXTURES_DIR / "mini_corpus.jsonl"
    if not path.exists():
        logger.warning("No fixture found at %s", path)
        return []

    items: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line:
            continue
        items.append(json.loads(line))
    return items


def _reciprocal_rank(ranked_ids: list[str], relevant_ids: set[str], k: int = 5) -> float:
    """MRR@k: reciprocal rank of first relevant item."""
    for rank, item_id in enumerate(ranked_ids[:k], start=1):
        if item_id in relevant_ids:
            return 1.0 / rank
    return 0.0


def _recall_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int = 5) -> float:
    """Recall@k: fraction of relevant items in top-k."""
    if not relevant_ids:
        return 0.0
    found = sum(1 for item_id in ranked_ids[:k] if item_id in relevant_ids)
    return found / len(relevant_ids)


def _ndcg_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int = 5) -> float:
    """nDCG@k (binary relevance)."""
    dcg = 0.0
    for rank, item_id in enumerate(ranked_ids[:k], start=1):
        if item_id in relevant_ids:
            dcg += 1.0 / __import__("math").log2(rank + 1)
    idcg = sum(1.0 / __import__("math").log2(i + 2) for i in range(min(len(relevant_ids), k)))
    return dcg / idcg if idcg > 0 else 0.0


async def save_eval_result(
    config_name: str,
    metric_name: str,
    metric_value: float,
    notes: str | None = None,
) -> None:
    """Persist one eval metric to the database."""
    async with async_session() as session:
        run = EvalRun(
            run_id=str(uuid.uuid4()),
            config_name=config_name,
            metric_name=metric_name,
            metric_value=metric_value,
            notes=notes,
        )
        session.add(run)
        await session.commit()


def run_eval(config_name: str = "dense") -> dict[str, float]:
    """Run retrieval eval for a given config and return metrics."""
    store = QdrantStore()
    index = BM25Index()

    fixtures = _load_fixture()
    if not fixtures:
        raise ValueError("No eval fixtures found")

    recalls: list[float] = []
    mrrs: list[float] = []
    ndcgs: list[float] = []

    for fixture in fixtures:
        question = fixture["question"]
        relevant = set(fixture.get("relevant_chunk_ids", []))

        if config_name == "dense":
            chunks = retrieve_dense(question, top_k=5)
        elif config_name == "hybrid":
            chunks = retrieve_hybrid(question, top_k=5)
        elif config_name == "rerank":
            from apps.api.retrieval.pipeline import retrieve

            chunks = retrieve(question, top_k=5, rerank=True)
        else:
            raise ValueError(f"Unknown config: {config_name}")

        retrieved_ids = [
            c.chunk_hash or c.qdrant_id or f"{c.paper_id}:{c.chunk_index}"
            for c in chunks
        ]

        recalls.append(_recall_at_k(retrieved_ids, relevant, 5))
        mrrs.append(_reciprocal_rank(retrieved_ids, relevant, 5))
        ndcgs.append(_ndcg_at_k(retrieved_ids, relevant, 5))

    metrics = {
        "recall_at_5": sum(recalls) / len(recalls),
        "mrr_at_5": sum(mrrs) / len(mrrs),
        "ndcg_at_5": sum(ndcgs) / len(ndcgs),
    }

    store.close()
    index.close()
    return metrics


async def save_all_metrics(config_name: str, metrics: dict[str, float]) -> None:
    """Save all metrics for one config."""
    for metric_name, value in metrics.items():
        await save_eval_result(config_name, metric_name, value)


def save_baseline(config_name: str, metrics: dict[str, float]) -> None:
    """Save baseline metrics to JSON file."""
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    path = BASELINES_DIR / f"baseline_{config_name}.json"
    path.write_text(
        json.dumps(
            {
                "config": config_name,
                "metrics": metrics,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def load_baseline(config_name: str) -> dict[str, Any] | None:
    """Load baseline metrics from JSON file."""
    path = BASELINES_DIR / f"baseline_{config_name}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))

