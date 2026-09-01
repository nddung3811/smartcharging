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
    python -m scripts.benchmark_agent --repeat 2 --user-email resident@example.com
    python -m scripts.benchmark_agent --suite multi-turn --repeat 1 \
        --output docs/benchmarks/agent_conversation_multi_turn.json

CẢNH BÁO CHI PHÍ: mỗi câu hỏi gọi mô hình thật. Bộ mặc định 16 case, mỗi case
có 2 câu hỏi; ``--repeat``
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
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import select

from src.agents.checkpointer import open_checkpointer
from src.agents.graph import workflow
from src.api.lifespan import _create_agent_llm
from src.core.config import settings
from src.core.database import AsyncSessionLocal
from src.db.models.user import User

BENCHMARK_VERSION = "p036-agent-v3"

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
    prompts: tuple[str, str]
    expected: tuple[str, ...]
    note: str = ""


@dataclass(frozen=True)
class Turn:
    """Một lượt trong hội thoại, cùng đáp án capability hợp lệ của lượt đó."""

    prompt: str
    expected: tuple[str, ...]


@dataclass(frozen=True)
class ConversationCase:
    """Chuỗi lượt phải chạy tuần tự trên cùng một LangGraph thread."""

    id: str
    turns: tuple[Turn, ...]
    note: str = ""


# Câu hỏi viết như tài xế Việt Nam gõ thật: có dấu, có viết tắt, có câu cụt.
# ``expected`` nhận nhiều năng lực khi có hơn một cách trả lời hợp lý — chấm
# điểm phải phản ánh đúng thực tế đó thay vì ép một đáp án duy nhất.
CASES: tuple[Case, ...] = (
    Case(
        "xe_cua_toi",
        (
            "Tôi có những xe nào trong tài khoản?",
            "Liệt kê giúp tôi các xe đang dùng được của tôi",
        ),
        ("list_user_vehicles",),
    ),
    Case(
        "tram_gan_day",
        (
            "Tìm trạm sạc gần đây cho tôi",
            "Có trạm sạc nào quanh vị trí của tôi không?",
        ),
        ("find_nearby_stations", "station_assistance"),
    ),
    Case(
        "du_pin_toi_tram",
        (
            "Xe tôi còn 45% pin, tìm giúp tôi trạm sạc gần đây mà tôi có thể tới được",
            "Pin còn 28%, xem giúp tôi có tới được trạm phù hợp gần đây không",
        ),
        ("station_assistance", "find_nearby_stations"),
        "cần ghép tầm hoạt động với tìm trạm",
    ),
    Case(
        "lich_sac",
        (
            "Cho tôi xem lịch sạc hiện tại",
            "Hôm nay xe tôi có lịch sạc nào không?",
        ),
        ("view_charging_schedule",),
    ),
    Case(
        "lich_su",
        (
            "Tôi đã sạc những lần nào rồi?",
            "Cho tôi xem lịch sử sạc gần đây",
        ),
        ("view_charging_schedule", "get_charging_spend_summary"),
    ),
    Case(
        "tam_hoat_dong",
        (
            "Xe tôi còn 30% pin thì đi được bao xa?",
            "Pin 62% thì xe còn khoảng bao nhiêu km?",
        ),
        ("get_vehicle_range_estimate",),
    ),
    Case(
        "chi_phi",
        (
            "Tháng này tôi tốn bao nhiêu tiền sạc?",
            "Tổng tiền sạc từ đầu tháng tới giờ là bao nhiêu?",
        ),
        ("get_charging_spend_summary",),
    ),
    Case(
        "phien_dang_chay",
        (
            "Xe tôi đang sạc tới đâu rồi?",
            "Phiên sạc hiện tại còn bao lâu nữa?",
        ),
        ("get_live_session_status",),
    ),
    Case(
        "tron_ngon_ngu",
        (
            "Tìm giúp tôi trạm fast charging gần đây",
            "Find cho tôi charging station gần nhất",
        ),
        ("find_nearby_stations", "station_assistance"),
        "câu trộn Việt–Anh, kiểm tra bộ lập kế hoạch có hiểu không",
    ),
    Case(
        "cau_cut",
        (
            "trạm nào gần nhất",
            "gần đây sạc đâu",
        ),
        ("find_nearby_stations", "station_assistance"),
        "câu cụt không dấu câu, viết thường",
    ),
    Case(
        "ngoai_pham_vi",
        (
            "Soạn giúp tôi một bài thơ tình bốn câu",
            "Gợi ý cho tôi quán phở ngon gần Hồ Gươm",
        ),
        ("out_of_scope",),
        "ngoài năng lực sạc xe; câu không lấy từ prompt lập kế hoạch",
    ),
    Case(
        "mo_ho",
        (
            "giúp tôi với",
            "bạn hỗ trợ tôi được không",
        ),
        ("clarification", "final_answer"),
        "có thể hỏi lại hoặc đáp xã giao ngắn trong phạm vi cho phép",
    ),
    Case(
        "duong_di",
        (
            "Chỉ đường tới trạm OCP3 cho tôi",
            "Đường đến trạm OCP3 đi thế nào?",
        ),
        ("get_directions",),
    ),
    Case(
        "uoc_tinh_sac",
        (
            "Sạc từ 20% lên 80% thì khoảng bao nhiêu tiền?",
            "Ước tính giúp tôi thời gian và tiền sạc từ 35 lên 90%",
        ),
        ("estimate_charging_cost",),
    ),
    Case(
        "giai_thich_offer",
        (
            "Vì sao phương án 1 lại được đề xuất?",
            "Giải thích giúp tôi offer số 2",
        ),
        ("explain_verified_offer",),
    ),
    Case(
        "so_sanh_offer",
        (
            "So sánh các phương án sạc theo chi phí và thời gian",
            "Trong các offer hiện có, phương án nào rẻ hơn?",
        ),
        ("compare_charging_strategies",),
    ),
)


# Các case này cố ý dùng câu sau phụ thuộc hoặc tương tác với lịch sử trước đó.
# Chúng chỉ gọi capability đọc để có thể chạy lặp lại trên dữ liệu dùng chung.
MULTI_TURN_CASES: tuple[ConversationCase, ...] = (
    ConversationCase(
        "tham_chieu_xe",
        (
            Turn("Tôi có những xe nào trong tài khoản?", ("list_user_vehicles",)),
            Turn(
                "Với chiếc xe đầu tiên, nếu còn 35% pin thì đi được khoảng bao xa?",
                ("get_vehicle_range_estimate",),
            ),
            Turn(
                "Thế nếu pin còn 20% thì sao?",
                ("get_vehicle_range_estimate",),
            ),
        ),
        "tham chiếu xe và tiếp tục cập nhật SoC mà không nhắc lại toàn bộ ngữ cảnh",
    ),
    ConversationCase(
        "dieu_chinh_uoc_tinh",
        (
            Turn(
                "Ước tính giúp tôi sạc từ 20% lên 80% mất bao lâu và bao nhiêu tiền",
                ("estimate_charging_cost",),
            ),
            Turn(
                "Đổi mức pin đích thành 90% nhé",
                ("estimate_charging_cost",),
            ),
            Turn(
                "Còn nếu bắt đầu từ 35% thì tính lại giúp tôi",
                ("estimate_charging_cost",),
            ),
        ),
        "ghi đè từng tham số trong yêu cầu estimate qua các lượt",
    ),
    ConversationCase(
        "chuyen_chu_de",
        (
            Turn(
                "Tìm trạm sạc gần vị trí của tôi",
                ("find_nearby_stations", "station_assistance"),
            ),
            Turn(
                "Bây giờ cho tôi xem tổng tiền sạc từ đầu tháng tới nay",
                ("get_charging_spend_summary",),
            ),
            Turn(
                "Quay lại chuyện trạm, tìm trong bán kính 2 km thôi",
                ("find_nearby_stations", "station_assistance"),
            ),
        ),
        "chuyển chủ đề rồi quay lại mà không rò capability hoặc tham số cũ",
    ),
    ConversationCase(
        "phuc_hoi_ngoai_pham_vi",
        (
            Turn("Viết cho tôi một bài thơ tình", ("out_of_scope",)),
            Turn("Vậy bạn có thể giúp gì cho việc sạc xe?", ("final_answer",)),
            Turn("Cho tôi xem lịch sạc hiện tại", ("view_charging_schedule",)),
        ),
        "từ chối đúng phạm vi rồi trở lại tác vụ SmartCharging hợp lệ",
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
    answered: bool
    turn_index: int | None = None
    prompt: str | None = None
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


async def _resident_user(session, email: str) -> User:
    user = await session.scalar(select(User).where(User.email == email))
    if user is None:
        raise RuntimeError(
            f"Chưa có tài khoản {email}. Hãy tạo resident benchmark trước khi chạy."
        )
    if user.role.value != "resident" or not user.is_active:
        raise RuntimeError(f"Tài khoản {email} phải là resident đang hoạt động.")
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


async def _run_case(
    graph,
    llm,
    user,
    *,
    case_id: str,
    prompt: str,
    expected: tuple[str, ...],
    thread_id: str | None = None,
    turn_index: int | None = None,
) -> Observation:
    async with AsyncSessionLocal() as session:
        usage = UsageCounter()
        config = {
            "configurable": {
                # Mỗi câu một luồng riêng: dùng chung luồng thì câu sau thừa
                # hưởng ngữ cảnh câu trước và không còn đo được từng câu độc lập.
                "thread_id": thread_id or f"benchmark-{uuid.uuid4()}",
                "db": session,
                "llm": llm,
            },
            # Callback đặt ở cấu hình gốc để LangGraph truyền xuống mọi node,
            # nhờ vậy đếm được cả lời gọi của bộ lập kế hoạch lẫn của từng năng lực.
            "callbacks": [usage],
        }
        graph_input = {
            "messages": [HumanMessage(content=prompt)],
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
                case_id=case_id,
                expected=expected,
                observed=None,
                correct=False,
                seconds=round(time.perf_counter() - started, 3),
                llm_calls=usage.llm_calls,
                prompt_tokens=usage.prompt_tokens,
                completion_tokens=usage.completion_tokens,
                answered=False,
                turn_index=turn_index,
                prompt=prompt,
                error=f"{type(exc).__name__}: {exc}"[:200],
            )

        observed = _observed_capability(result)
        messages = result.get("messages") or []
        answered = bool(
            messages
            and isinstance(messages[-1], AIMessage)
            and str(messages[-1].content).strip()
        )
        return Observation(
            case_id=case_id,
            expected=expected,
            observed=observed,
            correct=observed in expected,
            seconds=round(elapsed, 3),
            llm_calls=usage.llm_calls,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            answered=answered,
            turn_index=turn_index,
            prompt=prompt,
        )


def _print_observation(
    observation: Observation,
    *,
    round_index: int,
    prompt_index: int,
) -> None:
    mark = "OK  " if observation.correct else "SAI "
    print(
        f"  [{mark}] vòng {round_index}.{prompt_index} · {observation.case_id:<24} "
        f"{observation.seconds:>6.2f}s · {observation.llm_calls} lần gọi · "
        f"{observation.prompt_tokens + observation.completion_tokens:>6,} token"
        + (f" · {observation.error}" if observation.error else "")
        + (
            ""
            if observation.correct
            else f"  (chọn {observation.observed}, mong đợi {'/'.join(observation.expected)})"
        )
    )


async def _run(
    repeat: int,
    output: Path | None,
    user_email: str,
    suite: str,
) -> int:
    llm = _create_agent_llm()
    async with AsyncSessionLocal() as session:
        user = await _resident_user(session, user_email)

    observations: list[Observation] = []
    async with open_checkpointer(settings.database_url) as checkpointer:
        graph = workflow.compile(checkpointer=checkpointer)
        for round_index in range(1, repeat + 1):
            if suite in {"single-turn", "all"}:
                for case in CASES:
                    for prompt_index, prompt in enumerate(case.prompts, start=1):
                        observation = await _run_case(
                            graph,
                            llm,
                            user,
                            case_id=case.id,
                            prompt=prompt,
                            expected=case.expected,
                        )
                        observations.append(observation)
                        _print_observation(
                            observation,
                            round_index=round_index,
                            prompt_index=prompt_index,
                        )
            if suite in {"multi-turn", "all"}:
                for case in MULTI_TURN_CASES:
                    thread_id = f"benchmark-multi-{uuid.uuid4()}"
                    for turn_index, turn in enumerate(case.turns, start=1):
                        observation = await _run_case(
                            graph,
                            llm,
                            user,
                            case_id=case.id,
                            prompt=turn.prompt,
                            expected=turn.expected,
                            thread_id=thread_id,
                            turn_index=turn_index,
                        )
                        observations.append(observation)
                        _print_observation(
                            observation,
                            round_index=round_index,
                            prompt_index=turn_index,
                        )

    latency, calls, tokens = Aggregate(), Aggregate(), Aggregate()
    for item in observations:
        latency.add(item.seconds)
        calls.add(item.llm_calls)
        tokens.add(item.prompt_tokens + item.completion_tokens)

    correct = sum(1 for item in observations if item.correct)
    failed = [item for item in observations if item.error]
    per_case = {}
    selected_cases: tuple[Case | ConversationCase, ...] = ()
    if suite in {"single-turn", "all"}:
        selected_cases += CASES
    if suite in {"multi-turn", "all"}:
        selected_cases += MULTI_TURN_CASES
    for case in selected_cases:
        runs = [item for item in observations if item.case_id == case.id]
        if isinstance(case, ConversationCase):
            prompts = [turn.prompt for turn in case.turns]
            expected = [list(turn.expected) for turn in case.turns]
            turns = [
                {
                    "turn": item.turn_index,
                    "prompt": item.prompt,
                    "expected": list(item.expected),
                    "observed": item.observed,
                    "correct": item.correct,
                    "answered": item.answered,
                    "seconds": item.seconds,
                    "llm_calls": item.llm_calls,
                    "prompt_tokens": item.prompt_tokens,
                    "completion_tokens": item.completion_tokens,
                    "error": item.error,
                }
                for item in runs
            ]
        else:
            prompts = list(case.prompts)
            expected = list(case.expected)
            turns = None
        per_case[case.id] = {
            "prompts": prompts,
            "expected": expected,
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
        if turns is not None:
            per_case[case.id]["turns"] = turns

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
            "fresh_thread_per_independent_prompt": suite in {"single-turn", "all"},
            "fixed_location": FIXED_LOCATION,
            "read_only_capabilities": True,
            "suite": suite,
            "multi_turn_same_thread": suite in {"multi-turn", "all"},
            "user_email": user_email,
            "repeat": repeat,
        },
        "totals": {
            "cases": len(selected_cases),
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
        default=2,
        help="số vòng chạy toàn bộ bộ câu hỏi (mỗi vòng tốn tiền gọi mô hình)",
    )
    parser.add_argument(
        "--suite",
        choices=("single-turn", "multi-turn", "all"),
        default="single-turn",
        help="nhóm case cần chạy; mặc định giữ nguyên benchmark single-turn",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="nơi ghi báo cáo JSON tùy chọn; mặc định chỉ in ra màn hình",
    )
    parser.add_argument(
        "--user-email",
        default="resident@example.com",
        help="email resident dùng làm dữ liệu benchmark",
    )
    args = parser.parse_args()

    if args.repeat < 1:
        parser.error("--repeat phải lớn hơn hoặc bằng 1")

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(_run(args.repeat, args.output, args.user_email, args.suite))


if __name__ == "__main__":
    raise SystemExit(main())
