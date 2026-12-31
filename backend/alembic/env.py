import asyncio
from logging.config import fileConfig
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import pool
from alembic import context

from app.core.config import settings
from app.db.base import Base

# Import all models so Alembic can detect them
import app.models  # noqa: F401

config = context.config
# NOTE: URL is intentionally NOT set here at module level, because env.py is
# only imported once by Python. The URL is read fresh inside run_async_migrations
# and run_migrations_offline so that test fixtures can pass different cfg objects.

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    # Never fall back to alembic.ini: it holds a localhost placeholder that would
    # cause connection refused on Render. Tests pass their disposable database via
    # config.attributes, because `settings` is a singleton that may already point
    # at the developer's real database.
    return config.attributes.get("database_url") or settings.DATABASE_URL


def run_migrations_offline() -> None:
    url = _database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    url = _database_url()
    engine = create_async_engine(url, poolclass=pool.NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(do_run_migrations)
    await engine.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
