import asyncio
import os
from datetime import UTC, datetime
from typing import ClassVar
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.orm import DeclarativeBase, Mapped

from easehr.core.config import Settings
from easehr.database.base import Base
from easehr.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class ProbeBase(DeclarativeBase):
    """Isolated declarative base for testing."""


class Probe(UUIDPrimaryKeyMixin, TimestampMixin, ProbeBase):
    """Temporary model used to verify mixin behaviour."""

    __tablename__ = "mixins_probe"

    __table_args__: ClassVar[dict[str, list[str]]] = {
        "prefixes": ["TEMPORARY"],
    }

    name: Mapped[str]


def test_mixin_columns():
    """Verify the mixin column definitions."""

    table = Probe.__table__

    assert table.name not in Base.metadata.tables
    assert table.c.id.primary_key
    assert table.c.created_at.type.timezone
    assert table.c.updated_at.type.timezone
    assert not table.c.created_at.nullable
    assert not table.c.updated_at.nullable


def test_mixin_values(app_factory):
    """Verify UUID and timestamp behaviour in PostgreSQL."""

    password = os.getenv("EASEHR_TEST_RUNTIME_PASSWORD")

    if not password:
        pytest.skip("Requires the isolated Compose test database")

    settings = Settings(
        _env_file=None,
        environment="testing",
        EASEHR_DB_PASSWORD=password,
        db_host="127.0.0.1",
        db_port=55432,
        db_name="easehr_test",
    )

    asyncio.run(check_values(app_factory(settings)))


async def check_values(app):
    """Verify database-generated identifiers and timestamps."""

    async with (
        app.router.lifespan_context(app),
        app.state.session_factory() as session,
    ):
        identity = await session.execute(
            text("SELECT current_database(), current_user")
        )

        assert identity.one() == (
            "easehr_test",
            "easehr_runtime",
        )

        connection = await session.connection()

        await connection.run_sync(Probe.__table__.create)

        first = Probe(name="First")

        old = datetime(2000, 1, 1, tzinfo=UTC)

        second = Probe(
            name="Second",
            updated_at=old,
        )

        session.add_all([first, second])

        await session.flush()

        assert isinstance(first.id, UUID)
        assert first.id.version == 4
        assert first.id != second.id

        assert first.created_at.utcoffset() is not None
        assert first.created_at == first.updated_at

        original = second.created_at

        second.name = "Changed"

        await session.flush()
        await session.refresh(second)

        assert second.created_at == original
        assert second.updated_at > old
