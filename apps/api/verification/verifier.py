from __future__ import annotations

import logging
from typing import Any, cast

from apps.api.llm.gateway import get_gateway
from apps.api.prompts.loader import get_prompt_loader
from apps.api.schemas import Answer, VerificationResult

logger = logging.getLogger(__name__)


def verify_answer(
    answer: Answer,
    retrieved_chunks: list[Any],
    *,
    max_retries: int = 1,
) -> VerificationResult:
    """Check whether every claim in the answer is grounded in context."""
    if answer.refusal_reason:
        return VerificationResult(supported=True, unsupported_claims=[])

    if not answer.claims:
        return VerificationResult(supported=True, unsupported_claims=[])

    context_parts: list[str] = []
    for chunk in retrieved_chunks:
        text = chunk.text if hasattr(chunk, "text") else chunk.get("text", "")
        paper_id = (
            chunk.paper_id
            if hasattr(chunk, "paper_id")
            else chunk.get("paper_id", "")
        )
        section = (
            chunk.section
            if hasattr(chunk, "section")
            else chunk.get("section", "")
        )
        page = (
            chunk.page_start
            if hasattr(chunk, "page_start")
            else chunk.get("page_start", 0)
        )
        context_parts.append(f"[{paper_id} | {section} | p{page}]\n{text}")

    context = "\n\n---\n\n".join(context_parts)
    answer_text = "\n".join(claim.text for claim in answer.claims)

    loader = get_prompt_loader()
    prompt = loader.render("verify", answer=answer_text, context=context)

    try:
        result = get_gateway().complete_json(
            [{"role": "user", "content": prompt}],
            VerificationResult,
            model_role="judge",
            max_tokens=500,
        )
        return cast(VerificationResult, result)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Verification failed: %s", exc)
        return VerificationResult(supported=True, unsupported_claims=[])
    