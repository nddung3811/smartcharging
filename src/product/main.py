from dotenv import load_dotenv

# Product routes construct services while importing. Read local configuration
# before those imports; process environment values still take precedence.
load_dotenv()

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.errors import install_exception_handlers
from src.api.router import router as canonical_router
from src.api.routes.product import router as product_router
from src.api.routes.product_v2 import router as product_v2_router
from src.product.http_hardening import HttpHardeningMiddleware
from src.product.runtime_config import RuntimeConfig, cors_origins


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
