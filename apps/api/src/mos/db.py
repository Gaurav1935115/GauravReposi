from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from mos.config import get_settings

_settings = get_settings()
# Tests drive the app from several event loops, so pooled asyncpg connections can't be shared there.
_engine = (
    create_async_engine(_settings.database_url, poolclass=NullPool)
    if _settings.env == "test"
    else create_async_engine(_settings.database_url, pool_pre_ping=True)
)
SessionLocal = async_sessionmaker(_engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
