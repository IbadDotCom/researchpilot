from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from apps.api.config import settings

_METRIC_WINDOW = 100  # last N requests


@dataclass
class RequestMetric:
    latency_ms: int
    tokens: int
    cost_usd: float
    cache_hit: bool
    grounded: bool
    timestamp: float


class MetricsStore:
    """In-memory rolling metrics (resets on restart — fine for demo)."""

    def __init__(self) -> None:
        self.requests: deque[RequestMetric] = deque(maxlen=_METRIC_WINDOW)

    def record(
        self,
        latency_ms: int,
        tokens: int = 0,
        cost_usd: float = 0.0,
        cache_hit: bool = False,
        grounded: bool = True,
    ) -> None:
        self.requests.append(
            RequestMetric(
                latency_ms=latency_ms,
                tokens=tokens,
                cost_usd=cost_usd,
                cache_hit=cache_hit,
                grounded=grounded,
                timestamp=time.time(),
            )
        )

    def summary(self) -> dict[str, Any]:
        if not self.requests:
            return {
                "total_requests": 0,
                "avg_latency_ms": 0,
                "p50_latency_ms": 0,
                "p95_latency_ms": 0,
                "total_tokens": 0,
                "total_cost_usd": 0.0,
                "cache_hit_rate": 0.0,
                "groundedness_rate": 0.0,
            }

        lats = sorted(r.latency_ms for r in self.requests)
        n = len(lats)
        p50 = lats[int(n * 0.5)]
        p95 = lats[min(int(n * 0.95), n - 1)]

        total_tokens = sum(r.tokens for r in self.requests)
        total_cost = sum(r.cost_usd for r in self.requests)
        cache_hits = sum(1 for r in self.requests if r.cache_hit)
        grounded = sum(1 for r in self.requests if r.grounded)

        return {
            "total_requests": n,
            "avg_latency_ms": round(sum(lats) / n, 2),
            "p50_latency_ms": p50,
            "p95_latency_ms": p95,
            "total_tokens": total_tokens,
            "total_cost_usd": round(total_cost, 6),
            "cache_hit_rate": round(cache_hits / n, 4),
            "groundedness_rate": round(grounded / n, 4),
        }


metrics_store = MetricsStore()


def record_request(
    latency_ms: int,
    tokens: int = 0,
    cost_usd: float = 0.0,
    cache_hit: bool = False,
    grounded: bool = True,
) -> None:
    metrics_store.record(latency_ms, tokens, cost_usd, cache_hit, grounded)


def get_metrics() -> dict[str, Any]:
    return metrics_store.summary()
