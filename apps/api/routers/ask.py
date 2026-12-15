from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from apps.api.config import get_settings
from apps.api.deps import get_gateway_dep
from apps.api.guardrails.input import check_input
from apps.api.guardrails.output import check_output
from apps.api.llm.gateway import LLMGateway
from apps.api.prompts.loader import get_prompt_loader
from apps.api.retrieval.pipeline import retrieve
from apps.api.schemas import Answer, Citation, Claim
from apps.api.verification.verifier import verify_answer
from apps.api.guardrails.injection import filter_texts
from apps.api.agents.graph import graph as agent_graph

router = APIRouter()


class AskRequest(BaseModel):
    question: str
    top_k: int = 5
    filters: dict[str, Any] | None = None
    mode: str = "simple"


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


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

        yield _sse("status", {"stage": "retrieving"})

    # 2. Retrieve (agent mode or direct)
    chunks = []
    answer_text = ""
    confidence = 0.0

    if request.mode == "research":
        try:
            result = await asyncio.to_thread(
                agent_graph.invoke,
                {
                    "question": question,
                    "mode": "research",
                    "step_count": 0,
                    "tokens_used": 0,
                    "max_steps": 10,
                    "loop_detected": False,
                    "trace": [],
                },
                {"configurable": {"thread_id": "default"}},
            )
            chunks = result.get("retrieved_chunks", [])
            answer_text = result.get("answer", "")
            confidence = result.get("confidence", 0.0)

            yield _sse("status", {"stage": "generating", "chunks": len(chunks)})
            for word in answer_text.split():
                yield _sse("token", word + " ")
                await asyncio.sleep(0.01)
        except Exception as exc:  # noqa: BLE001
            yield _sse("error", {"error": f"Agent failed: {exc}"})
            return
    else:
        try:
            chunks = await asyncio.to_thread(
                retrieve, question, top_k=request.top_k, filters=request.filters
            )
        except Exception as exc:  # noqa: BLE001
            yield _sse("error", {"error": f"Retrieval failed: {exc}"})
            return

        if not chunks:
            yield _sse("error", {"error": "No relevant chunks found"})
            return

        yield _sse("status", {"stage": "generating", "chunks": len(chunks)})

        # 3. Build context (untrusted wrapping)
        context_parts: list[str] = []
        for i, chunk in enumerate(chunks, 1):
            safe_texts = filter_texts([chunk.text])
            text = safe_texts[0] if safe_texts else chunk.text
            context_parts.append(
                f"[{i}] {chunk.paper_id} | {chunk.section} | p{chunk.page_start}\n{text}"
            )
        context = "\n\n---\n\n".join(context_parts)

        loader = get_prompt_loader()
        system_prompt = loader.render(
            "system_answer",
            output_format="plain text with [1], [2] citation markers",
        )
        user_prompt = f"Context:\n{context}\n\nQuestion: {question}"

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        # 4. Stream answer tokens
        full_answer = ""
        try:
            async for token in gateway.acomplete_stream(
                messages, model_role="synth", max_tokens=1024
            ):
                full_answer += token
                yield _sse("token", token)
        except Exception as exc:  # noqa: BLE001
            yield _sse("error", {"error": f"Generation failed: {exc}"})
            return

        # 5. Citations
        citations = [
            {
                "paper_id": c.paper_id,
                "section": c.section,
                "page": c.page_start,
                "chunk_id": c.qdrant_id or c.chunk_hash,
            }
            for c in chunks
        ]

        # 6. Output guardrails
        answer = Answer(
            claims=[Claim(text=full_answer, citation_ids=[c.qdrant_id or c.chunk_hash for c in chunks])],
            citations=[Citation(paper_id=c.paper_id, section=c.section, page=c.page_start) for c in chunks],
            confidence=0.8,
        )
        output_check = check_output(answer, chunks)

        # 7. Verification (async, after streaming)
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
        }
        yield _sse("done", payload)

    return StreamingResponse(event_stream(), media_type="text/event-stream")
