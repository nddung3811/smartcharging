"""Kiểm tra cấu trúc đồ thị agent mà không cần LLM thật.

Hai test cũ gọi `agent.ainvoke({"query": ...})` theo state schema của
boilerplate ban đầu. `AgentState` hiện tại không có trường `query`, và mọi
lượt chạy thật đều cần OpenAI key, nên chúng luôn đỏ. Thay bằng smoke test
cấu trúc — chạy được offline và vẫn bắt được lỗi khi ai đó xoá nhầm node.
"""

from src.agents.graph import agent, build_graph, compiled_graph
from src.agents.state import AgentState

EXPECTED_NODES = {
    "classify_intent",
    "resolve_vehicle",
    "validate_required_data",
    "create_charging_request",
    "optimize_charging_request",
    "get_charging_schedule",
    "find_nearby_stations",
    "get_station_realtime",
    "list_user_vehicles",
    "cancel_charging_request",
    "approve_action",
    "reject_action",
    "general_response",
}


def test_graph_compiles():
    assert agent is compiled_graph
    assert build_graph() is not None


def test_graph_exposes_expected_nodes():
    nodes = set(agent.get_graph().nodes)
    missing = EXPECTED_NODES - nodes
    assert not missing, f"Thiếu node trong agent graph: {sorted(missing)}"


def test_agent_state_contract():
    keys = set(AgentState.__annotations__)
    for required in ("messages", "user_id", "intent", "approval_required"):
        assert required in keys, f"AgentState thiếu trường bắt buộc: {required}"
