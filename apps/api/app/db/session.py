import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings


class Database:
    """Own one async engine and create a fresh session for each unit of work."""

    def __init__(self, engine: AsyncEngine | None, connect_timeout_seconds: float) -> None:
        self.engine = engine
        self.connect_timeout_seconds = connect_timeout_seconds
        self.session_factory = (
            async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
            if engine is not None
            else None
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> "Database":
        if settings.database_url is None:
            return cls(None, settings.database_connect_timeout_seconds)
        engine = create_async_engine(
            str(settings.database_url),
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
            pool_timeout=settings.database_connect_timeout_seconds,
            connect_args={
                "timeout": settings.database_connect_timeout_seconds,
                "command_timeout": settings.database_connect_timeout_seconds,
            },
        )
        return cls(engine, settings.database_connect_timeout_seconds)

    async def ping(self) -> None:
        if self.engine is None:
            raise RuntimeError("DATABASE_URL is not configured")
        async with asyncio.timeout(self.connect_timeout_seconds):
            async with self.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        if self.session_factory is None:
            raise RuntimeError("DATABASE_URL is not configured")
        async with self.session_factory() as session:
            try:
                yield session
            except BaseException:
                await session.rollback()
                raise

    async def dispose(self) -> None:
        if self.engine is not None:
            await self.engine.dispose()


def get_database(request: Request) -> Database:
    return cast(Database, request.app.state.database)


async def get_db_session(
    database: Annotated[Database, Depends(get_database)],
) -> AsyncIterator[AsyncSession]:
    """Yield a scoped session; callers explicitly commit successful transactions."""
    async with database.session() as session:
        yield session
