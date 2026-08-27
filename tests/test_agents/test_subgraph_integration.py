import uuid

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from src.agents.flows import approval as approval_flow
from src.agents.flows import charging_request as charging_flow
from src.agents.graph import _workflow_outcome
from src.agents.state import AgentState


def test_nested_approval_interrupt_survives_graph_recompile_and_resumes_once(
    monkeypatch,
) -> None:
    approval_id = uuid.uuid4()
    executions = {"approve": 0, "reject": 0}

    def create(state, config=None):
        del state, config
        return {
            "approval_request_id": approval_id,
            "awaiting_approval": True,
            "next_action": "request_approval",
        }

    def request(state, config=None):
        del config
        resume = interrupt({"kind": "approval_required", "action": state["pending_action"]})
        decision = resume["decision"]
        return {
            "approval_decision": decision,
            "awaiting_approval": False,
            "next_action": "approve_action" if decision == "approve" else "reject_action",
        }

    def approve(state, config=None):
        del state, config
        executions["approve"] += 1
        return {"tool_result": {"ok": True}, "next_action": "action_response"}

    def reject(state, config=None):
        del state, config
        executions["reject"] += 1
        return {"tool_result": {"ok": True}, "next_action": "action_response"}

    def response(state, config=None):
        del state, config
        return {"messages": [AIMessage(content="Đã xử lý")], "next_action": "end"}

    monkeypatch.setattr(approval_flow, "approve_action_node", approve)
    monkeypatch.setattr(approval_flow, "reject_action_node", reject)
    monkeypatch.setattr(approval_flow, "request_approval_node", request)

    def compile_parent(checkpointer):
        child = approval_flow.build_approval_subgraph().compile()
        parent = StateGraph(AgentState)
        parent.add_node("create_approval_request", create)
        parent.add_node("approval_flow", child)
        parent.add_node("action_response", response)
        parent.add_edge(START, "create_approval_request")
        parent.add_edge("create_approval_request", "approval_flow")
        parent.add_conditional_edges(
            "approval_flow",
            _workflow_outcome,
            {"action_response": "action_response", "handle_error": END},
        )
        parent.add_edge("action_response", END)
        return parent.compile(checkpointer=checkpointer)

    checkpointer = MemorySaver()
    config = {"configurable": {"thread_id": "nested-approval"}}
    initial = {
        "pending_action": {
            "action_type": "pause_charging",
            "charging_session_id": str(uuid.uuid4()),
            "reason": "Người dùng yêu cầu",
            "proposed_value": {},
        },
        "trigger_source": "user",
    }

    first_graph = compile_parent(checkpointer)
    interrupted = first_graph.invoke(initial, config=config)
    assert interrupted["awaiting_approval"] is True
    assert executions == {"approve": 0, "reject": 0}

    # Recompile to model an application process restart while retaining the
    # durable checkpointer. The nested namespace must still be resumable.
    resumed_graph = compile_parent(checkpointer)
    completed = resumed_graph.invoke(
        Command(resume={"decision": "approve", "response_note": "OK"}),
        config=config,
    )
    assert completed["workflow_outcome"] == "completed"
    assert completed["awaiting_approval"] is False
    assert executions == {"approve": 1, "reject": 0}
    assert [message.content for message in completed["messages"]] == ["Đã xử lý"]


def test_charging_flow_preserves_follow_up_state_and_returns_business_outcome(
    monkeypatch,
) -> None:
    request_id = uuid.uuid4()

    def extract(state, config=None):
        del config
        if state.get("missing_fields"):
            return {
                "extracted_data": {"current_soc": 20, "target_soc": 80},
                "missing_fields": [],
                "next_action": "resolve_vehicle",
            }
        return {
            "extracted_data": {"current_soc": 20},
            "missing_fields": ["target_soc"],
            "next_action": "ask_missing_information",
        }

    def ask(state, config=None):
        del state, config
        return {"messages": [AIMessage(content="Mục tiêu bao nhiêu?")], "next_action": "wait_for_user"}

    def resolve(state, config=None):
        del config
        data = dict(state["extracted_data"])
        data["vehicle_id"] = uuid.uuid4()
        return {"extracted_data": data, "missing_fields": [], "next_action": "validate_required_data"}

    def validate(state, config=None):
        del state, config
        return {"missing_fields": [], "next_action": "create_charging_request"}

    def create(state, config=None):
        del state, config
        return {"charging_request_id": request_id, "next_action": "optimize_charging_request"}

    monkeypatch.setattr(charging_flow, "extract_charging_request_node", extract)
    monkeypatch.setattr(charging_flow, "ask_missing_information_node", ask)
    monkeypatch.setattr(charging_flow, "resolve_vehicle_node", resolve)
    monkeypatch.setattr(charging_flow, "validate_required_data_node", validate)
    monkeypatch.setattr(charging_flow, "create_charging_request_node", create)
    graph = charging_flow.build_charging_request_subgraph().compile()

    first = graph.invoke({"messages": [], "extracted_data": {}})
    assert first["workflow_outcome"] == "needs_user_input"
    assert first["missing_fields"] == ["target_soc"]

    second = graph.invoke(first)
    assert second["workflow_outcome"] == "created"
    assert second["charging_request_id"] == request_id
    assert second["extracted_data"]["current_soc"] == 20
