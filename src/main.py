from fastapi import FastAPI

from src.api.errors import install_exception_handlers
from src.api.router import router

app = FastAPI(
    title="P-036 EV Charging Coordination API",
    version="0.1.0",
)

install_exception_handlers(app)
app.include_router(router)
