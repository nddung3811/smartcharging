import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langchain_openai import ChatOpenAI
from sqlalchemy import func, select

from src.agents.checkpointer import open_checkpointer
from src.agents.graph import workflow
from src.core.config import settings
from src.core.database import AsyncSessionLocal, engine
from src.db.models.charging_session import ChargingSessionStatus
from src.schemas.charging_session import SessionTickRequest
from src.services.approval_request import ApprovalRequestService
from src.services.base import utc_now
from src.services.charging_schedule import ChargingScheduleService
from src.services.charging_session import ChargingSessionService
from src.services.overload import StationOverloadService
from src.services.proactive_notifications import ProactiveNotificationService
from src.services.telemetry import TelemetryService

logger = logging.getLogger(__name__)
LIFECYCLE_LOCK_KEY = 0x50303336574F524B


def _create_agent_llm() -> ChatOpenAI:
    """Build the configured OpenAI-compatible chat model."""

    if settings.llm_provider == "deepseek":
        return ChatOpenAI(
            api_key=settings.deepseek_api_key.get_secret_value(),
            model=settings.deepseek_model,
            base_url=settings.deepseek_base_url,
            temperature=settings.openai_temperature,
            # DeepSeek thinking mode rejects the forced tool choice emitted by
            # LangChain's function-calling structured output.
            extra_body={"thinking": {"type": "disabled"}},
        )
    return ChatOpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        model=settings.openai_model,
        temperature=settings.openai_temperature,
    )


async def _run_scheduled_session_cycle(graph, llm) -> bool:
    """Run one atomic cycle only while this transaction owns the worker lock."""
    async with AsyncSessionLocal() as session, session.begin():
        acquired = await session.scalar(
            select(func.pg_try_advisory_xact_lock(LIFECYCLE_LOCK_KEY))
        )
        if not acquired:
            return False
        service = ChargingSessionService(session)
        moment = utc_now()
        schedule_service = ChargingScheduleService(session)
        await schedule_service.expire_proposals(moment)
        await schedule_service.expire_orphaned_requests(moment)
        await ApprovalRequestService(session).expire_pending(moment)
        await service.expire_missed_confirmed_schedules(moment)
        # Due execution is allowed only after an explicit physical
        # check-in; the repository excludes un-plugged waiting rows.
        await service.activate_due_scheduled_sessions(moment)
        sessions = await service.sessions.list_by_statuses(
            [ChargingSessionStatus.CHARGING]
        )
        for charging_session in sessions:
            if (
                charging_session.last_meter_at is not None
                and charging_session.last_meter_at < moment
            ):
                elapsed = moment - charging_session.last_meter_at
                if elapsed.total_seconds() > 300:
                    await service.sessions.update(
                        charging_session, {"last_meter_at": moment}
                    )
                    continue
                try:
                    async with session.begin_nested():
                        await service.tick(
                            charging_session.id,
                            SessionTickRequest(measured_at=moment),
                        )
                except Exception:
                    logger.exception(
                        "Scheduled charging tick failed session_id=%s",
                        charging_session.id,
                    )
        overload = StationOverloadService(session, graph, llm)
        station_ids = {item.station_id for item in sessions}
        for station_id in station_ids:
            try:
                async with session.begin_nested():
                    await TelemetryService(
                        session
                    ).capture_simulated_station_load(station_id, moment)
                    await overload.process_station(station_id)
            except Exception:
                logger.exception(
                    "Station overload processing failed station_id=%s",
                    station_id,
                )
        await ProactiveNotificationService(session).process()
        return True


async def _scheduled_session_worker(graph, llm) -> None:
    while True:
        try:
            await _run_scheduled_session_cycle(graph, llm)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Scheduled charging activation failed")
        await asyncio.sleep(5)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Quản lý vòng đời của FastAPI application.

    Code trước yield chạy khi ứng dụng khởi động.
    Code sau yield chạy khi ứng dụng dừng.
    """

    logger.info(
        "Starting %s version %s in %s environment",
        settings.app_name,
        settings.app_version,
        settings.app_env,
    )

    async with open_checkpointer(settings.database_url) as checkpointer:
        app.state.agent_graph = workflow.compile(checkpointer=checkpointer)
        app.state.agent_llm = _create_agent_llm()
        app.state.langgraph_checkpointer = checkpointer
        worker = asyncio.create_task(
            _scheduled_session_worker(app.state.agent_graph, app.state.agent_llm)
        )
        try:
            yield
        finally:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass

    logger.info(
        "Shutting down %s",
        settings.app_name,
    )

    await engine.dispose()
