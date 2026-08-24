from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.exception_handlers import register_exception_handlers
from src.api.lifespan import lifespan
from src.api.router import api_v1_router
from src.api.routes.health import router as health_router
from src.core.config import settings


def create_application() -> FastAPI:
    """Tạo và cấu hình FastAPI application."""

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        docs_url=settings.docs_url,
        redoc_url=settings.redoc_url,
        openapi_url=settings.openapi_url,
        lifespan=lifespan,
        description=(
            "Backend API for the Smart City EV Charging Agent."
        ),
    )

    application.include_router(health_router)

    # Thứ tự quan trọng: add_middleware chèn vào đầu stack, nên middleware
    # đăng ký SAU sẽ nằm NGOÀI. CORS phải nằm ngoài lớp bắt lỗi thì response
    # 500 mới mang được header CORS.
    register_exception_handlers(application)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(
        api_v1_router,
        prefix=settings.api_v1_prefix,
    )

    return application


app = create_application()
