from fastapi import APIRouter, HTTPException

from src.api.schemas.product import AcceptRequest, ChatRequest, DemoControlRequest
from src.product.demo import ProductDemoService

service = ProductDemoService()
router = APIRouter(prefix="/api/product", tags=["product-mvp"])


@router.get("/snapshot")
def snapshot() -> dict:
    return service.snapshot()


@router.post("/driver/chat")
def driver_chat(request: ChatRequest) -> dict:
    return service.recommend(request.request_id, request.utterance)


@router.post("/driver/requests/{request_id}/accept")
def driver_accept(request_id: str, request: AcceptRequest) -> dict:
    try:
        return service.accept(request_id, request.utterance)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/demo/control")
def demo_control(request: DemoControlRequest) -> dict:
    if request.action == "reset":
        service.reset()
    else:
        service.inject_fault()
    return service.snapshot()


@router.post("/operator/copilot")
def operator_copilot(request: ChatRequest) -> dict:
    snapshot = service.snapshot()
    text = request.utterance.lower()
    if "disrupt" in text or "fault" in text:
        answer = "RQ-1042 was disrupted after the trusted RUNTIME event CHARGER_FAULTED at Station C C-02. The workflow is BLOCKED_BY_FAULT; no vehicle movement or commit was performed."
        evidence = ["evt-fault", "evt-disrupted"]
    elif "attention" in text:
        answer = f"There are {len(snapshot['notifications'])} action-required notification(s)."
        evidence = [n["id"] for n in snapshot["notifications"]]
    else:
        answer = "I can explain trusted runtime events, verifier results, workflow state and safe next steps."
        evidence = []
    return {"answer": answer, "evidence": evidence, "mutated_runtime": False}


@router.get("/comparison")
def comparison() -> dict:
    return {
        "scenario": "CONGESTION_DEMO",
        "provenance": "PURE_SYNTHETIC",
        "same_workload": True,
        "same_constraints": True,
        "same_acceptance_semantics": True,
        "same_denominator": 4,
        "results": [
            {
                "policy": "NEAREST_STATION",
                "average_wait_minutes": 18.0,
                "unserved_rate": 0.25,
                "hard_constraint_violations": 0,
            },
            {
                "policy": "LEAST_LOADED",
                "average_wait_minutes": 12.0,
                "unserved_rate": 0.25,
                "hard_constraint_violations": 0,
            },
            {
                "policy": "EARLIEST_COMPLETION",
                "average_wait_minutes": 9.0,
                "unserved_rate": 0.0,
                "hard_constraint_violations": 0,
            },
            {
                "policy": "P036_OPTIMIZED",
                "average_wait_minutes": 8.0,
                "unserved_rate": 0.0,
                "hard_constraint_violations": 0,
            },
        ],
    }
