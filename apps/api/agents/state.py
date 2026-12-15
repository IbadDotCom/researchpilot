from __future__ import annotations

from typing import Any, Literal

from langgraph.graph import MessagesState
from typing_extensions import TypedDict


class AgentState(MessagesState, total=False):
    """State carried through the agent graph."""

    question: str
    mode: Literal["simple", "research", "compare"]
    sub_questions: list[str]
    current_sub_question: str | None
    retrieved_chunks: list[dict[str, Any]]
    evidence_grade: Literal["sufficient", "insufficient", "missing"]
    fetch_new_needed: bool
    answer: str | None
    citations: list[dict[str, Any]]
    confidence: float
    step_count: int
    tokens_used: int
    max_steps: int
    loop_detected: bool
    trace: list[dict[str, Any]]

