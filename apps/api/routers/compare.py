from __future__ import annotations

import asyncio
from typing import cast

from fastapi import APIRouter, HTTPException

from apps.api.llm.gateway import get_gateway
from apps.api.prompts.loader import get_prompt_loader
from apps.api.retrieval.pipeline import retrieve_hybrid
from apps.api.schemas import CompareTable

router = APIRouter()


@router.post("/compare", response_model=CompareTable)
async def compare_papers(
    paper_a_id: str,
    paper_b_id: str,
    aspects: list[str] | None = None,
) -> CompareTable:
    """Compare two papers on given aspects.

    Body:
        {
          "paper_a_id": "2305.14314",
          "paper_b_id": "2401.00001",
          "aspects": ["methodology", "results", "limitations"]
        }
    """
    if not aspects:
        aspects = ["methodology", "results", "limitations", "contributions"]

    gateway = get_gateway()
    loader = get_prompt_loader()

    # Retrieve chunks for both papers (sync, so run in thread)
    def _fetch(paper_id: str) -> list:
        return retrieve_hybrid(
            f"paper {paper_id}", top_k=10, filters={"paper_id": paper_id}
        )

    try:
        chunks_a, chunks_b = await asyncio.gather(
            asyncio.to_thread(_fetch, paper_a_id),
            asyncio.to_thread(_fetch, paper_b_id),
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Retrieval failed: {exc}") from exc

    if not chunks_a:
        raise HTTPException(status_code=404, detail=f"No chunks found for paper {paper_a_id}")
    if not chunks_b:
        raise HTTPException(status_code=404, detail=f"No chunks found for paper {paper_b_id}")

    context_a = "\n\n".join(
        f"[{c.section} p{c.page_start}] {c.text}" for c in chunks_a[:8]
    )
    context_b = "\n\n".join(
        f"[{c.section} p{c.page_start}] {c.text}" for c in chunks_b[:8]
    )

    prompt = loader.render(
        "compare",
        context_a=context_a,
        context_b=context_b,
        aspects=", ".join(aspects),
    )

    try:
        result = await gateway.acomplete_json(
            [{"role": "user", "content": prompt}],
            CompareTable,
            model_role="synth",
            max_tokens=1500,
        )
        return cast(CompareTable, result)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

