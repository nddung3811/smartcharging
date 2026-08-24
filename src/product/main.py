from contextlib import asynccontextmanager
import os

from dotenv import dotenv_values
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.errors import install_exception_handlers
from src.api.router import router as canonical_router
from src.api.routes.product import router as product_router
from src.api.routes.product_v2 import router as product_v2_router
from src.product.http_hardening import HttpHardeningMiddleware
from src.product.runtime_config import RuntimeConfig, cors_origins

def _load_local_llm_configuration() -> None:
    """Load only LLM settings from .env without replacing runtime database configuration."""
    try:
        values = dotenv_values(".env")
    except OSError:
        return
    for key in (
        "OPENAI_API_KEY",
        "P036_LLM_MODE",
        "P036_LLM_MODEL",
        "P036_CONVERSATION_LLM_ENABLED",
        "P036_CONVERSATION_TIMEOUT_SECONDS",
        "P036_DRIVER_EXPLANATION_LLM_ENABLED",
        "P036_DRIVER_EXPLANATION_TIMEOUT_SECONDS",
        "P036_NOTIFICATION_LLM_ENABLED",
    ):
        value = values.get(key)
        if value and key not in os.environ:
            os.environ[key] = value


_load_local_llm_configuration()


@asynccontextmanager
async def lifespan(application: FastAPI):
    del application
    RuntimeConfig.from_environment().validate()
    yield


app = FastAPI(title="P-036 Product MVP", version="1.0.0", lifespan=lifespan)
app.add_middleware(HttpHardeningMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Driver-Session"],
)
install_exception_handlers(app)
app.include_router(canonical_router)
app.include_router(product_router)
app.include_router(product_v2_router)
