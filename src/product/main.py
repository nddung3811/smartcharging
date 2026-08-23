from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.errors import install_exception_handlers
from src.api.router import router as canonical_router
from src.api.routes.product import router as product_router
from src.api.routes.product_v2 import router as product_v2_router

app = FastAPI(title="P-036 Product MVP", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Driver-Session"],
)
install_exception_handlers(app)
app.include_router(canonical_router)
app.include_router(product_router)
app.include_router(product_v2_router)
