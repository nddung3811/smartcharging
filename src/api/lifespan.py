import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langchain_openai import ChatOpenAI

from src.agents.checkpointer import open_checkpointer
from src.agents.graph import workflow
from src.core.config import settings
from src.core.database import engine

logger = logging.getLogger(__name__)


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
        app.state.agent_llm = ChatOpenAI(
            api_key=settings.openai_api_key.get_secret_value(),
            model=settings.openai_model,
            temperature=settings.openai_temperature,
        )
        app.state.langgraph_checkpointer = checkpointer

        yield

    logger.info(
        "Shutting down %s",
        settings.app_name,
    )

    await engine.dispose()
