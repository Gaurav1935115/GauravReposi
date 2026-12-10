from alembic import context
from sqlalchemy import create_engine, pool

from mos.config import get_settings
from mos.models import Base

target_metadata = Base.metadata


def sync_url() -> str:
    return get_settings().database_url.replace("+asyncpg", "+psycopg")


def run_offline() -> None:
    context.configure(url=sync_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    engine = create_engine(sync_url(), poolclass=pool.NullPool)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
