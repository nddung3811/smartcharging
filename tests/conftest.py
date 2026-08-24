from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from src.core.event_loop import ensure_psycopg_event_loop_policy

# Phải chạy trước khi pytest-asyncio tạo event loop đầu tiên.
ensure_psycopg_event_loop_policy()


@pytest_asyncio.fixture
async def client():
    """Async HTTP client for testing API endpoints.

    App được import bên trong fixture: các bộ test thuần thuật toán
    (domain/optimization/runtime/network_offers) không cần database,
    Mapbox hay OpenAI để chạy được.
    """
    from src.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def mock_llm():
    """Mock LLM to avoid calling OpenAI during tests.

    Usage in test:
        def test_something(mock_llm):
            # LLM calls will return mock response instead of hitting OpenAI
            ...
    """
    mock = AsyncMock()
    mock.ainvoke.return_value = AsyncMock(content="Mocked LLM response")
    return mock
