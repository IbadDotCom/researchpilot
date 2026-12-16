from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from apps.api.agents.nodes import (
    fetch_new_node,
    grade_evidence_node,
    planner_node,
    retrieve_node,
    router_node,
    synthesize_node,
    verify_node,
)
from apps.api.agents.state import AgentState


def route_after_router(state: AgentState) -> str:
    mode = state.get("mode", "simple")
    return "planner" if mode == "research" else "retrieve"


def route_after_grade(state: AgentState) -> str:
    grade = state.get("evidence_grade", "insufficient")
    if grade == "sufficient":
        return "synthesize"
    if state.get("fetch_new_needed", False):
        return "fetch_new"
    return "synthesize"


def route_after_verify(state: AgentState) -> str:
    confidence = state.get("confidence", 0.0)
    step_count = state.get("step_count", 0)
    if confidence < 0.5 and step_count < 10:
        return "retrieve"
    return END


def build_graph():
    workflow = StateGraph(AgentState)

    workflow.add_node("router", router_node)
    workflow.add_node("planner", planner_node)
    workflow.add_node("retrieve", retrieve_node)
    workflow.add_node("grade_evidence", grade_evidence_node)
    workflow.add_node("fetch_new", fetch_new_node)
    workflow.add_node("synthesize", synthesize_node)
    workflow.add_node("verify", verify_node)

    workflow.add_edge(START, "router")
    workflow.add_conditional_edges("router", route_after_router)
    workflow.add_edge("planner", "retrieve")
    workflow.add_edge("retrieve", "grade_evidence")
    workflow.add_conditional_edges("grade_evidence", route_after_grade)
    workflow.add_edge("fetch_new", "retrieve")
    workflow.add_edge("synthesize", "verify")
    workflow.add_conditional_edges("verify", route_after_verify)

    memory = MemorySaver()
    return workflow.compile(checkpointer=memory)


graph = build_graph()

