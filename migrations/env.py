import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from src.core.asyncio_compat import configure_windows_selector_event_loop
from src.core.config import settings
from src.db import models  # noqa: F401 -- register model metadata for Alembic
from src.db.base import Base

# Alembic Config object.
config = context.config


# Đọc cấu hình logging từ alembic.ini.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# Không lấy URL thật từ alembic.ini.
# Ghi đè bằng DATABASE_URL trong .env.
config.set_main_option(
    "sqlalchemy.url",
    settings.database_url.replace("%", "%%"),
)


# Metadata Alembic dùng cho autogenerate.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """
    Chạy migration ở offline mode.

    Offline mode không cần mở kết nối database.
    Alembic chỉ sinh câu SQL ra output.
    """

    url = config.get_main_option("sqlalchemy.url")

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={
            "paramstyle": "named",
        },
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """
    Chạy migration bằng SQLAlchemy synchronous connection
    được bọc bên trong Async Engine.
    """

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Tạo Async Engine và chạy migration online."""

    connectable = async_engine_from_config(
        config.get_section(
            config.config_ini_section,
            {},
        ),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Khởi động quá trình migration online."""

    configure_windows_selector_event_loop()
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
