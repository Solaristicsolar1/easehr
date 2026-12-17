import asyncio
import os

import httpx
import pytest
from sqlalchemy import event, text

from easehr.core.config import Settings


def test_database(app_factory):
    """Verify the complete database lifecycle."""

    password = os.getenv("EASEHR_TEST_RUNTIME_PASSWORD")

    if not password:
        pytest.skip("Run with the isolated Compose test database")

    config = Settings(
        _env_file=None,
        environment="testing",
        EASEHR_DB_PASSWORD=password,
        db_host="127.0.0.1",
        db_port=55432,
        db_name="easehr_test",
        db_pool_size=1,
        db_max_overflow=0,
    )

    asyncio.run(check_database(app_factory(config)))


async def check_database(app):
    """Test readiness, transactions and resource cleanup."""

    disposed = []

    async with app.router.lifespan_context(app):
        engine = app.state.engine

        event.listen(
            engine.sync_engine,
            "engine_disposed",
            disposed.append,
        )

        # Verify FastAPI database readiness.
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/health/ready")

            assert response.status_code == 200

            assert response.json() == {
                "status": "ready",
                "database": "connected",
            }

        # Verify session creation and transaction commit.
        async with app.state.session_factory() as session:
            async with session.begin():
                row = await session.execute(
                    text("SELECT current_database(), current_user")
                )

                assert row.one() == ("easehr_test", "easehr_runtime")

                flags = await session.execute(
                    text("""
                        SELECT
                            rolsuper,
                            rolbypassrls,
                            rolcreatedb,
                            rolcreaterole,
                            has_schema_privilege(
                                'public',
                                'CREATE'
                            ),
                            pg_has_role(
                                'easehr_migrator',
                                'MEMBER'
                            )
                        FROM pg_roles
                        WHERE rolname = current_user
                    """)
                )

                assert flags.one() == (False,) * 6

                await session.execute(text("CREATE TEMP TABLE probe (n int)"))

                await session.execute(text("INSERT INTO pg_temp.probe VALUES (1)"))

            # Verify transaction rollback.
            await session.execute(text("INSERT INTO pg_temp.probe VALUES (2)"))

            await session.rollback()

            rows = await session.scalars(text("SELECT n FROM pg_temp.probe"))

            assert rows.all() == [1]

        # Verify the session released its connection.
        assert engine.pool.checkedout() == 0

    # Verify engine disposal during application shutdown.
    assert disposed == [engine.sync_engine]
