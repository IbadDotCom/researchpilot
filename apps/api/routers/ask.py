from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from apps.api.cache.semantic import SemanticCache
from apps.api.config import get_settings
from apps.api.deps import get_gateway_dep
from apps.api.guardrails.input import check_input
from apps.api.guardrails.output import check_output
from apps.api.llm.gateway import LLMGateway
from apps.api.prompts.loader import get_prompt_loader
from apps.api.retrieval.pipeline import retrieve_hybrid
from apps.api.schemas import Answer, Citation, Claim
from apps.api.verification.verifier import verify_answer
from apps.api.guardrails.injection import filter_texts
from apps.api.observability.tracing import observe

router = APIRouter()

cache = SemanticCache()


class AskRequest(BaseModel):
    question: str
    top_k: int = 5
    filters: dict[str, Any] | None = None
    mode: str = "simple"


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _build_context(chunks: list[Any]) -> str:
    context_parts: list[str] = []
    for i, chunk in enumerate(chunks, 1):
        safe_texts = filter_texts([chunk.text])
        text = safe_texts[0] if safe_texts else chunk.text
        context_parts.append(
            f"[{i}] {chunk.paper_id} | {chunk.section} | p{chunk.page_start}\n{text}"
        )
    return "\n\n---\n\n".join(context_parts)


async def _stream_answer(
    gateway: LLMGateway,
    question: str,
    chunks: list[Any],
    mode: str,
) -> tuple[str, list[dict[str, Any]], float]:
    """Generate answer (direct or agent mode) and return text, citations, confidence."""
    loader = get_prompt_loader()
    context = _build_context(chunks)

    if mode == "research":
        from apps.api.agents.graph import graph as agent_graph

        result = await asyncio.to_thread(
            agent_graph.invoke,
            {
                "question": question,
                "mode": "research",
                "step_count": 0,
                "max_steps": 10,
                "loop_detected": False,
                "trace": [],
            },
            {"configurable": {"thread_id": "default"}},
        )
        answer_text = result.get("answer", "")
        citations = result.get("citations", [])
        confidence = result.get("confidence", 0.0)
    else:
        system_prompt = loader.render(
            "system_answer",
            output_format="plain text with citation markers [1], [2]",
        )
        user_prompt = f"Context:\n{context}\n\nQuestion: {question}"

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        answer_text = await gateway.acomplete(
            messages,
            model_role="synth",
            max_tokens=1024,
        )

        citations = [
            {
                "paper_id": c.paper_id,
                "section": c.section,
                "page": c.page_start,
                "chunk_id": c.qdrant_id or c.chunk_hash,
            }
            for c in chunks[:5]
        ]
        confidence = 0.8 if chunks else 0.2

    return answer_text, citations, confidence


@observe(name="ask_endpoint", capture_input=True)
@router.post("/ask")
async def ask(request: AskRequest) -> StreamingResponse:
    settings = get_settings()
    gateway: LLMGateway = get_gateway_dep()

    async def event_stream():
        start = time.perf_counter()

        # 1. Input guardrails
        check = check_input(request.question)
        if not check.passed:
            yield _sse("error", {"error": check.blocked_reason})
            return
        question = check.sanitized

        # 2. Semantic cache check
        cached = cache.get(question)
        if cached:
            yield _sse("status", {"stage": "cache_hit", "similarity": cached["similarity"]})
            yield _sse("token", cached["answer"])
            yield _sse("done", {
                "answer": cached["answer"],
                "citations": cached["citations"],
                "cache_hit": True,
                "similarity": cached["similarity"],
            })
            return

        yield _sse("status", {"stage": "retrieving"})

        # 3. Retrieve
        try:
            chunks = await asyncio.to_thread(
                retrieve_hybrid, question, top_k=request.top_k, filters=request.filters
            )
        except Exception as exc:  # noqa: BLE001
            yield _sse("error", {"error": f"Retrieval failed: {exc}"})
            return

        if not chunks:
            yield _sse("error", {"error": "No relevant chunks found"})
            return

        yield _sse("status", {"stage": "generating", "chunks": len(chunks)})

        # 4. Generate (direct or agent)
        try:
            answer_text, citations, confidence = await _stream_answer(
                gateway, question, chunks, request.mode
            )
        except Exception as exc:  # noqa: BLE001
            yield _sse("error", {"error": f"Generation failed: {exc}"})
            return

        # 5. Stream tokens
        full_answer = ""
        for word in answer_text.split():
            full_answer += word + " "
            yield _sse("token", word + " ")
            await asyncio.sleep(0.01)
        full_answer = full_answer.strip()

        # 6. Answer object + output guardrails
        answer = Answer(
            claims=[
                Claim(
                    text=full_answer,
                    citation_ids=[c["chunk_id"] or c["paper_id"] for c in citations],
                )
            ],
            citations=[
                Citation(
                    paper_id=c["paper_id"],
                    section=c["section"],
                    page=c["page"],
                )
                for c in citations
            ],
            confidence=confidence,
        )
        output_check = check_output(answer, chunks)

        # 7. Verification
        verification = await asyncio.to_thread(verify_answer, answer, chunks)

        latency_ms = int((time.perf_counter() - start) * 1000)

        payload = {
            "answer": full_answer,
            "citations": citations,
            "issues": output_check.issues,
            "verification": {
                "supported": verification.supported,
                "unsupported_claims": verification.unsupported_claims,
            },
            "latency_ms": latency_ms,
            "cache_hit": False,
        }

        # 8. Cache only if verified
        if output_check.passed and verification.supported:
            cache.set(question, full_answer, citations)

        yield _sse("done", payload)

    return StreamingResponse(event_stream(), media_type="text/event-stream")
