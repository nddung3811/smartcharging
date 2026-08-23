from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from src.product.persistence.models import Base


@dataclass(frozen=True)
class Database:
    engine: Engine
    sessions: sessionmaker[Session]

    @contextmanager
    def transaction(self) -> Iterator[Session]:
        session = self.sessions()
        try:
            with session.begin():
                yield session
        finally:
            session.close()

    def create_schema_for_test(self) -> None:
        """Create tables only for disposable tests; deployed environments use Alembic."""
        Base.metadata.create_all(self.engine)


def database_from_url(database_url: str, *, app_env: str = "development") -> Database:
    normalized_env = app_env.strip().lower()
    if normalized_env == "production" and database_url.startswith("sqlite"):
        raise ValueError("SQLite is not supported for production Product state")
    connect_args = {"check_same_thread": False, "timeout": 30} if database_url.startswith("sqlite") else {}
    engine = create_engine(database_url, pool_pre_ping=True, connect_args=connect_args)
    if database_url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def enable_sqlite_foreign_keys(dbapi_connection: object, connection_record: object) -> None:
            del connection_record
            cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return Database(engine=engine, sessions=sessionmaker(engine, expire_on_commit=False))
