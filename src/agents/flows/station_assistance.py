"""Fixed compound flow for compatible-station and reachability assistance."""

from langgraph.graph import END, START, StateGraph

from src.agents.nodes.station_assistance import station_assistance_node
from src.agents.routing import outcome_node
from src.agents.state import AgentState


def _result(state: AgentState) -> str:
    if state.get("error_code") or state.get("error_message"):
        return "failed"
    return "needs_user_input" if state.get("next_action") == "wait_for_user" else "responded"


def build_station_assistance_subgraph() -> StateGraph:
    graph = StateGraph(AgentState)
    graph.add_node("assist", station_assistance_node)
    graph.add_node("responded", outcome_node("responded"))
    graph.add_node("needs_user_input", outcome_node("needs_user_input"))
    graph.add_node("failed", outcome_node("failed"))
    graph.add_edge(START, "assist")
    graph.add_conditional_edges(
        "assist",
        _result,
        {
            "responded": "responded",
            "needs_user_input": "needs_user_input",
            "failed": "failed",
        },
    )
    graph.add_edge("responded", END)
    graph.add_edge("needs_user_input", END)
    graph.add_edge("failed", END)
    return graph


__all__ = ["build_station_assistance_subgraph"]
