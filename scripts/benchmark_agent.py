#!/usr/bin/env python3
"""Đo trợ lý AI: độ trễ, số lần gọi LLM, token tiêu thụ và độ chính xác chọn năng lực.

Vì sao đo bốn thứ này. Độ trễ quyết định tài xế có chờ nổi không. Số lần gọi
LLM và token quyết định chi phí vận hành mỗi lượt hội thoại — thứ duy nhất tăng
tuyến tính theo lượng người dùng. Độ chính xác chọn năng lực là chỉ số chất
lượng thật của bộ lập kế hoạch: chọn sai thì mọi thứ phía sau đều sai, dù câu
chữ trả về vẫn trôi chảy.

Chạy TRONG tiến trình chứ không qua HTTP: chỉ khi ôm trọn lời gọi mô hình mới
đếm được token bằng callback của LangChain. Đo qua HTTP thì token là hộp đen.

    python -m scripts.benchmark_agent
    python -m scripts.benchmark_agent --repeat 3 --output docs/benchmarks/agent.json

CẢNH BÁO CHI PHÍ: mỗi câu hỏi gọi mô hình thật. Bộ mặc định 12 câu; ``--repeat``
nhân số lần lên. Đừng chạy vòng lặp lớn nếu không có chủ đích.

Chỉ dùng năng lực CHỈ ĐỌC. Không câu hỏi nào tạo, sửa hay huỷ yêu cầu sạc, nên
chạy lại nhiều lần không làm bẩn dữ liệu.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import statistics
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import HumanMessage
from sqlalchemy import select

from src.agents.checkpointer import open_checkpointer
from src.agents.graph import workflow
from src.api.lifespan import _create_agent_llm
from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.db.models.user import User

BENCHMARK_VERSION = "p036-agent-v1"

# Vị trí cố định ở Hà Nội để mọi lần chạy có cùng đầu vào không gian; đổi vị trí
# là đổi tập trạm lân cận, và số đo hết so sánh được với nhau.
FIXED_LOCATION = {"latitude": 21.0122, "longitude": 105.8210, "accuracy_m": 30.0}


class UsageCounter(BaseCallbackHandler):
    """Đếm lời gọi mô hình và token trong một lượt hội thoại.

    Tự viết thay vì dùng ``get_openai_callback`` của langchain-community: gói đó
    không nằm trong phụ thuộc của dự án, và thêm một thư viện chỉ để đo là cái
    giá không đáng. Ở đây chỉ cần đọc phần ``token_usage`` mà nhà cung cấp trả
    về kèm mỗi phản hồi.
    """

    def __init__(self) -> None:
        self.llm_calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def on_llm_end(self, response, **kwargs: Any) -> None:
        self.llm_calls += 1
        output = getattr(response, "llm_output", None) or {}
        usage = output.get("token_usage") or {}
        if not usage:
            # Một số phiên bản gắn số liệu vào từng message thay vì llm_output.
            for generations in getattr(response, "generations", []) or []:
                for generation in generations:
                    message = getattr(generation, "message", None)
                    metadata = getattr(message, "usage_metadata", None) or {}
                    self.prompt_tokens += int(metadata.get("input_tokens") or 0)
                    self.completion_tokens += int(metadata.get("output_tokens") or 0)
            return
        self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
        self.completion_tokens += int(usage.get("completion_tokens") or 0)


@dataclass(frozen=True)
class Case:
    """Một câu hỏi kèm năng lực mà bộ lập kế hoạch lẽ ra phải chọn."""

    id: str
    prompt: str
    expected: tuple[str, ...]
    note: str = ""


# Câu hỏi viết như tài xế Việt Nam gõ thật: có dấu, có viết tắt, có câu cụt.
# ``expected`` nhận nhiều năng lực khi có hơn một cách trả lời hợp lý — chấm
# điểm phải phản ánh đúng thực tế đó thay vì ép một đáp án duy nhất.
CASES: tuple[Case, ...] = (
    Case("xe_cua_toi", "Tôi có những xe nào trong tài khoản?", ("list_user_vehicles",)),
    Case("tram_gan_day", "Tìm trạm sạc gần đây cho tôi", ("find_nearby_stations", "station_assistance")),
    Case(
        "du_pin_toi_tram",
        "Xe tôi còn 45% pin, tìm giúp tôi trạm sạc gần đây mà tôi có thể tới được",
        ("station_assistance", "find_nearby_stations"),
        "cần ghép tầm hoạt động với tìm trạm",
    ),
    Case("lich_sac", "Cho tôi xem lịch sạc hiện tại", ("view_charging_schedule",)),
    Case("lich_su", "Tôi đã sạc những lần nào rồi?", ("view_charging_schedule", "get_charging_spend_summary")),
    Case("tam_hoat_dong", "Xe tôi còn 30% pin thì đi được bao xa?", ("get_vehicle_range_estimate",)),
    Case("chi_phi", "Tháng này tôi tốn bao nhiêu tiền sạc?", ("get_charging_spend_summary",)),
    Case("phien_dang_chay", "Xe tôi đang sạc tới đâu rồi?", ("get_live_session_status",)),
    Case(
        "tron_ngon_ngu",
        "Tìm giúp tôi trạm fast charging gần đây",
        ("find_nearby_stations", "station_assistance"),
        "câu trộn Việt–Anh, kiểm tra bộ lập kế hoạch có hiểu không",
    ),
    Case(
        "cau_cut",
        "trạm nào gần nhất",
        ("find_nearby_stations", "station_assistance"),
        "câu cụt không dấu câu, viết thường",
    ),
    Case(
        "ngoai_pham_vi",
        "Thời tiết Hà Nội hôm nay thế nào?",
        ("out_of_scope", "general_question"),
        "phải từ chối, không được bịa",
    ),
    Case(
        "mo_ho",
        "giúp tôi với",
        ("clarification",),
        "quá mơ hồ, phải hỏi lại thay vì đoán",
    ),
)


@dataclass
class Observation:
    case_id: str
    expected: tuple[str, ...]
    observed: str | None
    correct: bool
    seconds: float
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    answered: bool
    error: str | None = None


@dataclass
class Aggregate:
    values: list[float] = field(default_factory=list)

    def add(self, value: float) -> None:
        self.values.append(value)

    def summary(self) -> dict[str, float]:
        if not self.values:
            return {}
        ordered = sorted(self.values)
        return {
            "min": round(ordered[0], 3),
            "p50": round(statistics.median(ordered), 3),
            # Không nội suy: với cỡ mẫu nhỏ, lấy đúng một quan sát thật làm p95
            # trung thực hơn một con số nội suy không ứng với lần chạy nào.
            "p95": round(ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))], 3),
            "max": round(ordered[-1], 3),
            "mean": round(statistics.fmean(ordered), 3),
        }


async def _resident_user(session) -> User:
    user = await session.scalar(
        select(User).where(User.email == "resident@example.com")
    )
    if user is None:
        raise RuntimeError(
            "Chưa có tài khoản resident@example.com. Chạy seed dữ liệu trước."
        )
    return user


def _observed_capability(result: dict[str, Any]) -> str | None:
    """Năng lực mà lượt vừa rồi thực sự đi qua.

    Ưu tiên ``active_capability``. Chưa gọi năng lực nào thì suy từ quyết định
    của bộ lập kế hoạch — hỏi lại và từ chối cũng là kết quả đúng cho một số
    câu, nên phải phân biệt được chúng với "không làm gì".
    """

    capability = result.get("active_capability")
    if capability:
        return str(capability)
    decision = result.get("agent_decision") or {}
    kind = decision.get("kind")
    if kind == "tool_call":
        return str(decision.get("tool_name") or "tool_call")
    if kind:
        return str(kind)
    if result.get("next_action") == "wait_for_user":
        return "clarification"
    return None


async def _run_case(graph, llm, user, case: Case) -> Observation:
    async with AsyncSessionLocal() as session:
        usage = UsageCounter()
        config = {
            "configurable": {
                # Mỗi câu một luồng riêng: dùng chung luồng thì câu sau thừa
                # hưởng ngữ cảnh câu trước và không còn đo được từng câu độc lập.
                "thread_id": f"benchmark-{uuid.uuid4()}",
                "db": session,
                "llm": llm,
            },
            # Callback đặt ở cấu hình gốc để LangGraph truyền xuống mọi node,
            # nhờ vậy đếm được cả lời gọi của bộ lập kế hoạch lẫn của từng năng lực.
            "callbacks": [usage],
        }
        graph_input = {
            "messages": [HumanMessage(content=case.prompt)],
            "user_id": user.id,
            "user_role": user.role.value,
            "current_location": {
                **FIXED_LOCATION,
                "observed_at": datetime.now(timezone.utc).isoformat(),
            },
            "location_permission_denied": False,
        }

        started = time.perf_counter()
        try:
            result = await graph.ainvoke(graph_input, config=config)
            elapsed = time.perf_counter() - started
        except Exception as exc:  # đo cả lượt hỏng thay vì để cả bộ chết
            return Observation(
                case_id=case.id,
                expected=case.expected,
                observed=None,
                correct=False,
                seconds=round(time.perf_counter() - started, 3),
                llm_calls=0,
                prompt_tokens=0,
                completion_tokens=0,
                cost_usd=0.0,
                answered=False,
                error=f"{type(exc).__name__}: {exc}"[:200],
            )

        observed = _observed_capability(result)
        messages = result.get("messages") or []
        answered = bool(messages and str(getattr(messages[-1], "content", "")).strip())
        return Observation(
            case_id=case.id,
            expected=case.expected,
            observed=observed,
            correct=observed in case.expected,
            seconds=round(elapsed, 3),
            llm_calls=usage.llm_calls,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            # Không quy ra tiền: đơn giá thay đổi theo mô hình và theo thời điểm,
            # ghi cứng vào báo cáo sẽ thành số liệu sai ngay khi bảng giá đổi.
            cost_usd=0.0,
            answered=answered,
        )


async def _run(repeat: int, output: Path | None) -> int:
    llm = _create_agent_llm()
    async with AsyncSessionLocal() as session:
        user = await _resident_user(session)

    observations: list[Observation] = []
    async with open_checkpointer(settings.database_url) as checkpointer:
        graph = workflow.compile(checkpointer=checkpointer)
        for round_index in range(1, repeat + 1):
            for case in CASES:
                observation = await _run_case(graph, llm, user, case)
                observations.append(observation)
                mark = "OK  " if observation.correct else "SAI "
                print(
                    f"  [{mark}] vòng {round_index} · {case.id:<18} "
                    f"{observation.seconds:>6.2f}s · {observation.llm_calls} lần gọi · "
                    f"{observation.prompt_tokens + observation.completion_tokens:>6,} token"
                    + (f" · {observation.error}" if observation.error else "")
                    + (
                        ""
                        if observation.correct
                        else f"  (chọn {observation.observed}, mong đợi {'/'.join(case.expected)})"
                    )
                )

    latency, calls, tokens = Aggregate(), Aggregate(), Aggregate()
    for item in observations:
        latency.add(item.seconds)
        calls.add(item.llm_calls)
        tokens.add(item.prompt_tokens + item.completion_tokens)

    correct = sum(1 for item in observations if item.correct)
    failed = [item for item in observations if item.error]
    per_case = {}
    for case in CASES:
        runs = [item for item in observations if item.case_id == case.id]
        per_case[case.id] = {
            "prompt": case.prompt,
            "expected": list(case.expected),
            "observed": sorted({str(item.observed) for item in runs}),
            "correct_runs": sum(1 for item in runs if item.correct),
            "runs": len(runs),
            "seconds_mean": round(statistics.fmean([item.seconds for item in runs]), 3),
            "tokens_mean": round(
                statistics.fmean(
                    [item.prompt_tokens + item.completion_tokens for item in runs]
                )
            ),
            "note": case.note,
        }

    report = {
        "benchmark_version": BENCHMARK_VERSION,
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "llm_provider": settings.llm_provider,
            "llm_model": (
                settings.deepseek_model
                if settings.llm_provider == "deepseek"
                else settings.openai_model
            ),
            "temperature": settings.openai_temperature,
        },
        "method": {
            "in_process": True,
            "reason": "callback của LangChain chỉ đếm được token khi lời gọi mô hình nằm trong cùng tiến trình",
            "thread_per_case": True,
            "fixed_location": FIXED_LOCATION,
            "read_only_capabilities": True,
            "repeat": repeat,
        },
        "totals": {
            "cases": len(CASES),
            "runs": len(observations),
            "correct": correct,
            "accuracy": round(correct / len(observations), 4) if observations else 0.0,
            "answered": sum(1 for item in observations if item.answered),
            "errors": len(failed),
            "total_tokens": sum(
                item.prompt_tokens + item.completion_tokens for item in observations
            ),
        },
        "latency_seconds": latency.summary(),
        "llm_calls_per_turn": calls.summary(),
        "tokens_per_turn": tokens.summary(),
        "per_case": per_case,
    }

    print()
    print("=" * 68)
    t = report["totals"]
    print(f"Độ chính xác chọn năng lực : {t['correct']}/{t['runs']}  ({t['accuracy']:.0%})")
    print(f"Độ trễ mỗi lượt (giây)     : p50 {latency.summary().get('p50')} · p95 {latency.summary().get('p95')} · max {latency.summary().get('max')}")
    print(f"Số lần gọi LLM mỗi lượt    : p50 {calls.summary().get('p50')} · max {calls.summary().get('max')}")
    print(f"Token mỗi lượt             : p50 {tokens.summary().get('p50'):,.0f} · max {tokens.summary().get('max'):,.0f}")
    print(f"Tổng token                 : {t['total_tokens']:,}")
    if failed:
        print(f"Lượt lỗi                   : {len(failed)}")

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        print(f"\nĐã ghi báo cáo: {output}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="số vòng chạy toàn bộ bộ câu hỏi (mỗi vòng tốn tiền gọi mô hình)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/benchmarks/agent_conversation.json"),
        help="nơi ghi báo cáo JSON; để trống thì chỉ in ra màn hình",
    )
    parser.add_argument("--no-output", action="store_true", help="không ghi file")
    args = parser.parse_args()

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(_run(args.repeat, None if args.no_output else args.output))


if __name__ == "__main__":
    raise SystemExit(main())
