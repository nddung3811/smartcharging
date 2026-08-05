import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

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

    yield

    logger.info(
        "Shutting down %s",
        settings.app_name,
    )

    await engine.dispose()
