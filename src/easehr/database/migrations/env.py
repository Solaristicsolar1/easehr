import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from easehr.core.config import MigrationSettings
from easehr.database.models import Base

# Import each module that defines mapped models here as it is added.
target_metadata = Base.metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(
        config.config_file_name,
        disable_existing_loggers=False,
    )


def run_offline() -> None:
    """Generate migration SQL without connecting to PostgreSQL."""

    context.configure(
        dialect_name="postgresql",
        # psql consumes the script directly. Preserve PostgreSQL %ROWTYPE literals.
        dialect_opts={"paramstyle": "named"},
        target_metadata=target_metadata,
        literal_binds=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations(connection: Connection) -> None:
    """Execute migrations using an established connection."""

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    """Run migrations using an asynchronous database engine."""

    engine = create_async_engine(
        MigrationSettings().database_url,
        poolclass=NullPool,
        hide_parameters=True,
    )

    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)

    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    asyncio.run(run_online())
