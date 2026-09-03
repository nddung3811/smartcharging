from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy.engine import make_url


def checkpoint_connection_string(database_url: str) -> str:
    """Convert a SQLAlchemy psycopg URL into a native psycopg connection URL."""

    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise ValueError("LangGraph persistence requires a PostgreSQL database")
    native_url = url.set(drivername="postgresql")
    return native_url.render_as_string(hide_password=False)


@asynccontextmanager
async def open_checkpointer(
    database_url: str,
) -> AsyncGenerator[AsyncPostgresSaver]:
    """Open and initialize the application-wide async LangGraph checkpointer."""

    connection_string = checkpoint_connection_string(database_url)
    async with AsyncPostgresSaver.from_conn_string(connection_string) as checkpointer:
        await checkpointer.setup()
        yield checkpointer


__all__ = ["checkpoint_connection_string", "open_checkpointer"]
