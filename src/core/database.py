from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.core.config import settings

engine = create_async_engine(
    settings.database_url,
    echo=settings.app_env == "development",
    pool_pre_ping=True,
)


AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Cung cấp một database session cho mỗi request.

    FastAPI sẽ đóng session sau khi request kết thúc.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            # Authentication and other read dependencies may autobegin a
            # transaction before the service layer runs. Commit the request's
            # unit of work so writes performed inside that transaction are not
            # rolled back when the session closes.
            await session.commit()
        except Exception:
            await session.rollback()
            raise
