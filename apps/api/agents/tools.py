from __future__ import annotations

import re
from typing import Any

from pipelines.ingestion.arxiv_client import normalize_arxiv_id
from pipelines.ingestion.pipeline import IngestionPipeline


def search_corpus(query: str, top_k: int = 5) -> list[dict[str, Any]]:
    """Search the corpus for relevant chunks."""
    from apps.api.retrieval.pipeline import retrieve_hybrid

    chunks = retrieve_hybrid(query, top_k=top_k)
    return [
        {
            "text": c.text,
            "paper_id": c.paper_id,
            "section": c.section,
            "page": c.page_start,
            "score": c.score,
        }
        for c in chunks
    ]


def fetch_arxiv(arxiv_id: str) -> dict[str, Any]:
    """Download and ingest a new paper from arXiv."""
    try:
        arxiv_id = normalize_arxiv_id(arxiv_id)
    except ValueError as exc:
        return {"error": str(exc)}

    pipeline = IngestionPipeline()
    result = pipeline.ingest_paper(arxiv_id, force=True)
    pipeline.close()
    return result


def calculator(expression: str) -> str:
    """Evaluate a simple mathematical expression."""
    allowed = re.compile(r"^[0-9\s\+\-\*\/\(\)\.]+$")
    if not allowed.match(expression):
        return "Error: invalid expression"
    try:
        result = eval(expression, {"__builtins__": {}}, {})
        return str(result)
    except Exception as exc:
        return f"Error: {exc}"

