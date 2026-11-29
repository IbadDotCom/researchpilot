from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from apps.api.schemas import Answer

logger = logging.getLogger(__name__)

CONFIDENCE_THRESHOLD = 0.3


@dataclass
class OutputCheckResult:
    passed: bool
    issues: list[str] = field(default_factory=list)
    sanitized_answer: Answer | None = None


def check_output(answer: Answer, retrieved_chunks: list[Any]) -> OutputCheckResult:
    """Validate an LLM answer against retrieved context."""
    issues: list[str] = []

    valid_papers = set()
    for chunk in retrieved_chunks:
        paper_id = (
            chunk.paper_id
            if hasattr(chunk, "paper_id")
            else chunk.get("paper_id", "")
        )
        if paper_id:
            valid_papers.add(paper_id)

    for citation in answer.citations:
        if citation.paper_id and citation.paper_id not in valid_papers:
            issues.append(f"Citation references unknown paper: {citation.paper_id}")

    if not answer.refusal_reason:
        for i, claim in enumerate(answer.claims):
            if not claim.citation_ids and not answer.citations:
                issues.append(f"Claim {i + 1} has no citations")

    if (
        answer.confidence < CONFIDENCE_THRESHOLD
        and not answer.refusal_reason
        and not answer.citations
    ):
        issues.append(f"Low confidence ({answer.confidence:.2f}) with no citations")

    passed = len(issues) == 0
    if not passed:
        logger.warning("Output check issues: %s", issues)

    return OutputCheckResult(
        passed=passed, issues=issues, sanitized_answer=answer
    )
