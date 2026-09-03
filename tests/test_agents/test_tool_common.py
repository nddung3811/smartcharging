from unittest.mock import AsyncMock

import pytest

from src.agents.tools._common import run_tool


@pytest.mark.asyncio
async def test_unexpected_tool_failure_rolls_back_injected_session() -> None:
    session = AsyncMock()

    async def operation() -> None:
        raise RuntimeError("database write failed")

    result = await run_tool(operation, session=session)

    assert result["ok"] is False
    assert result["error"]["code"] == "internal_error"
    session.rollback.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_successful_tool_does_not_rollback_session() -> None:
    session = AsyncMock()

    async def operation() -> dict[str, bool]:
        return {"ok": True}

    result = await run_tool(operation, session=session)

    assert result == {"ok": True}
    session.rollback.assert_not_awaited()
