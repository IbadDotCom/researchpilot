from __future__ import annotations

import json
import logging
from typing import Any, cast

from apps.api.agents.state import AgentState
from apps.api.llm.gateway import get_gateway
from apps.api.prompts.loader import get_prompt_loader
from apps.api.retrieval.pipeline import retrieve_hybrid

logger = logging.getLogger(__name__)


def router_node(state: AgentState) -> AgentState:
    """Classify question intent: simple vs research."""
    question = state.get("question", "")
    comparison_keywords = ["compare", "difference", "versus", "vs", "better", "worse"]
    is_complex = any(kw in question.lower() for kw in comparison_keywords) or len(question) > 200

    state["mode"] = "research" if is_complex else "simple"
    state["step_count"] = state.get("step_count", 0) + 1
    state["trace"] = state.get("trace", []) + [{"node": "router", "mode": state["mode"]}]
    return state


def planner_node(state: AgentState) -> AgentState:
    """Break complex questions into sub-questions."""
    question = state.get("question", "")
    loader = get_prompt_loader()
    prompt = loader.render("planner", question=question)

    gateway = get_gateway()
    try:
        text = gateway.complete(
            [{"role": "user", "content": prompt}],
            model_role="router",
            max_tokens=300,
        )
        try:
            data = json.loads(text)
            sub_questions = data.get("sub_questions", [question])
        except (json.JSONDecodeError, AttributeError):
            sub_questions = [question]
    except Exception:
        sub_questions = [question]

    state["sub_questions"] = sub_questions
    state["current_sub_question"] = sub_questions[0] if sub_questions else question
    state["step_count"] = state.get("step_count", 0) + 1
    state["trace"] = state.get("trace", []) + [{"node": "planner", "sub_questions": sub_questions}]
    return state


def retrieve_node(state: AgentState) -> AgentState:
    """Retrieve chunks for current sub-question."""
    sub_question = state.get("current_sub_question") or state.get("question", "")
    filters: dict[str, Any] | None = cast(dict[str, Any] | None, state.get("filters", {}))
    chunks = retrieve_hybrid(sub_question, top_k=10, filters=filters)
    retrieved = [
        {
            "text": c.text,
            "paper_id": c.paper_id,
            "section": c.section,
            "page": c.page_start,
            "score": c.score,
            "chunk_hash": c.chunk_hash,
        }
        for c in chunks
    ]

    existing = state.get("retrieved_chunks", [])
    state["retrieved_chunks"] = existing + retrieved
    state["step_count"] = state.get("step_count", 0) + 1
    state["trace"] = state.get("trace", []) + [{"node": "retrieve", "chunks": len(retrieved)}]
    return state


def grade_evidence_node(state: AgentState) -> AgentState:
    """Check if retrieved evidence is sufficient."""
    chunks = state.get("retrieved_chunks", [])

    if not chunks:
        state["evidence_grade"] = "missing"
        state["fetch_new_needed"] = True
        return state

    context = "\n\n".join(
        f"[{c['paper_id']} | {c['section']} | p{c['page']}] {c['text']}"
        for c in chunks[:10]
    )

    loader = get_prompt_loader()
    prompt = loader.render("verify", answer=state.get("question", ""), context=context)

    gateway = get_gateway()
    try:
        text = gateway.complete(
            [{"role": "user", "content": prompt}],
            model_role="judge",
            max_tokens=300,
        )
        data = json.loads(text)
        supported = data.get("supported", False)
    except Exception:
        supported = len(chunks) >= 3

    state["evidence_grade"] = "sufficient" if supported else "insufficient"
    state["fetch_new_needed"] = not supported
    state["step_count"] = state.get("step_count", 0) + 1
    trace_entry = {"node": "grade_evidence", "grade": state["evidence_grade"]}
    state["trace"] = state.get("trace", []) + [trace_entry]
    return state


def fetch_new_node(state: AgentState) -> AgentState:
    """Fetch new papers from arXiv if evidence is missing."""
    question = state.get("question", "")
    try:
        from pathlib import Path

        from pipelines.ingestion.arxiv_client import ArxivClient
        client = ArxivClient(Path("data/papers"))
        client.fetch_metadata([question[:50]])
        client.close()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Fetch new failed: %s", exc)

    state["fetch_new_needed"] = False
    state["step_count"] = state.get("step_count", 0) + 1
    state["trace"] = state.get("trace", []) + [{"node": "fetch_new"}]
    return state


def synthesize_node(state: AgentState) -> AgentState:
    """Generate final answer from retrieved chunks."""
    question = state.get("question", "")
    chunks = state.get("retrieved_chunks", [])

    context = "\n\n".join(
        f"[{c['paper_id']} | {c['section']} | p{c['page']}] {c['text']}"
        for c in chunks[:10]
    )

    loader = get_prompt_loader()
    prompt = loader.render(
        "system_answer",
        output_format="plain text with citation markers [1], [2]",
    )
    user_prompt = f"Context:\n{context}\n\nQuestion: {question}"

    gateway = get_gateway()
    try:
        answer = gateway.complete(
            [
                {"role": "system", "content": prompt},
                {"role": "user", "content": user_prompt},
            ],
            model_role="synth",
            max_tokens=1024,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("Synthesis failed: %s", exc)
        answer = "I couldn't generate an answer at this time."

    citations = [
        {"paper_id": c["paper_id"], "section": c["section"], "page": c["page"]}
        for c in chunks[:5]
    ]

    state["answer"] = answer
    state["citations"] = citations
    state["confidence"] = 0.8 if chunks else 0.2
    state["step_count"] = state.get("step_count", 0) + 1
    state["trace"] = state.get("trace", []) + [{"node": "synthesize"}]
    return state


def verify_node(state: AgentState) -> AgentState:
    """Verify groundedness of the answer."""
    answer = state.get("answer", "")
    chunks = state.get("retrieved_chunks", [])

    if not answer or not chunks:
        state["confidence"] = 0.0
        return state

    context = "\n\n".join(
        f"[{c['paper_id']} | {c['section']} | p{c['page']}] {c['text']}"
        for c in chunks[:10]
    )

    loader = get_prompt_loader()
    prompt = loader.render("verify", answer=answer, context=context)

    gateway = get_gateway()
    try:
        text = gateway.complete(
            [{"role": "user", "content": prompt}],
            model_role="judge",
            max_tokens=300,
        )
        data = json.loads(text)
        supported = data.get("supported", True)
    except Exception:
        supported = True

    state["confidence"] = 0.3 if not supported else min(state.get("confidence", 0.8), 0.95)
    state["step_count"] = state.get("step_count", 0) + 1
    state["trace"] = state.get("trace", []) + [{"node": "verify", "supported": supported}]
    return state

