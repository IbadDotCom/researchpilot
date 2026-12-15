from __future__ import annotations

import logging
import re
from typing import Any

from pipelines.ingestion.arxiv_client import normalize_arxiv_id
from pipelines.ingestion.pipeline import IngestionPipeline
from apps.api.retrieval.pipeline import retrieve_hybrid

logger = logging.getLogger(__name__)


def search_corpus(query: str, top_k: int = 5) -> list[dict[str, Any]]:
    try:
        chunks = retrieve_hybrid(query, top_k=top_k)
        return [
            {
                "text": c.text,
                "paper_id": c.paper_id,
                "title": c.title,
                "section": c.section,
                "page": c.page_start,
                "score": c.score,
            }
            for c in chunks
        ]
    except Exception as exc:
        logger.exception("search_corpus failed")
        return [{"error": str(exc)}]


def fetch_arxiv(arxiv_id: str) -> dict[str, Any]:
    try:
        arxiv_id = normalize_arxiv_id(arxiv_id)
    except ValueError as exc:
        return {"error": f"Invalid arXiv ID: {exc}"}

    pipeline = IngestionPipeline()
    try:
        result = pipeline.ingest_paper(arxiv_id, force=True)
        return result
    except Exception as exc:
        logger.exception("fetch_arxiv failed")
        return {"error": str(exc)}
    finally:
        pipeline.close()


def calculator(expression: str) -> str:
    allowed = re.compile(r"^[0-9\s\+\-\*\/\(\)\.]+$")
    if not allowed.match(expression or ""):
        return "Error: Invalid expression — only numbers and + - * / () are allowed."

    try:
        result = eval(expression, {"__builtins__": {}}, {})
        return str(result)
    except Exception as exc:
        return f"Error: {exc}"
    