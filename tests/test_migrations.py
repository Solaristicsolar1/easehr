import asyncio
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from easehr.core.config import MigrationSettings, Settings
from easehr.database.session import create_database_engine

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def migrated_db(clean_env, monkeypatch):
    """Prepare the isolated database with all migrations applied."""

    password = os.getenv("EASEHR_TEST_MIGRATOR_PASSWORD")

    if not password:
        pytest.skip("Requires the isolated Compose test database")

    monkeypatch.setenv("EASEHR_MIGRATOR_PASSWORD", password)
    monkeypatch.setenv("EASEHR_ENVIRONMENT", "testing")
    monkeypatch.setenv("EASEHR_DB_HOST", "127.0.0.1")
    monkeypatch.setenv("EASEHR_DB_PORT", "55432")
    monkeypatch.setenv("EASEHR_DB_NAME", "easehr_test")

    config = Config(str(ROOT / "alembic.ini"))

    command.upgrade(config, "head")

    return config


def test_migrations_match_models(migrated_db):
    """Verify migration history matches registered models."""

    command.check(migrated_db)


def test_organisations(migrated_db, monkeypatch):
    """Verify organisation constraints and access restrictions."""

    monkeypatch.setenv(
        "EASEHR_DB_PASSWORD",
        os.environ["EASEHR_TEST_RUNTIME_PASSWORD"],
    )

    asyncio.run(check_organisations())


async def check_organisations():
    """Verify organisation storage using isolated database roles."""

    owner = create_database_engine(MigrationSettings().database_url)

    runtime = create_database_engine(Settings().database_url)

    try:
        async with owner.connect() as connection:
            # Verify that RLS is enabled.
            rls_enabled = await connection.scalar(
                text("""
                    SELECT relrowsecurity
                    FROM pg_class
                    WHERE oid = 'public.organisations'::regclass
                """)
            )

            assert rls_enabled is True

            # Verify that duplicate display names are permitted.
            insert = text(
                "INSERT INTO organisations (name) VALUES (:name) RETURNING id"
            )

            first = await connection.scalar(
                insert,
                {"name": "Sample"},
            )

            second = await connection.scalar(
                insert,
                {"name": "Sample"},
            )

            assert first != second

            # Verify that whitespace-only names are rejected.
            with pytest.raises(IntegrityError) as error:
                await connection.execute(
                    insert,
                    {"name": " \t "},
                )

            assert error.value.orig.sqlstate == "23514"

            await connection.rollback()

        # Verify that the runtime role cannot read organisations.
        async with runtime.connect() as connection:
            current_user = await connection.scalar(text("SELECT current_user"))

            assert current_user == "easehr_runtime"

            with pytest.raises(DBAPIError) as denied:
                await connection.execute(text("SELECT id FROM public.organisations"))

            assert denied.value.orig.sqlstate == "42501"

    finally:
        await runtime.dispose()
        await owner.dispose()


def test_users(migrated_db, monkeypatch):
    monkeypatch.setenv(
        "EASEHR_DB_PASSWORD",
        os.environ["EASEHR_TEST_RUNTIME_PASSWORD"],
    )

    asyncio.run(check_users())


async def check_users():
    owner = create_database_engine(
        MigrationSettings().database_url,
    )

    runtime = create_database_engine(
        Settings().database_url,
    )

    try:
        async with owner.connect() as conn:
            assert await conn.scalar(
                text("""
                    SELECT
                        relrowsecurity
                        AND pg_get_userbyid(relowner) = 'easehr_migrator'
                    FROM pg_class
                    WHERE oid = 'public.users'::regclass
                """)
            )

            insert = text("""
                INSERT INTO public.users (email)
                VALUES (:email)
                RETURNING
                    id,
                    email_verified_at,
                    disabled_at,
                    created_at,
                    updated_at
            """)

            row = (
                await conn.execute(
                    insert,
                    {"email": "Ada@example.com"},
                )
            ).one()

            assert row.id is not None
            assert row.email_verified_at is None
            assert row.disabled_at is None

            assert row.created_at == row.updated_at
            assert row.created_at.utcoffset() is not None

            for email, code in [
                ("ada@example.com", "23505"),
                ("a b@example.com", "23514"),
                ("a" * 65 + "@example.com", "23514"),
                ("a@EXAMPLE.com", "23514"),
                (None, "23502"),
            ]:
                with pytest.raises(IntegrityError) as error:
                    async with conn.begin_nested():
                        await conn.execute(
                            insert,
                            {"email": email},
                        )

                assert error.value.orig.sqlstate == code

            await conn.rollback()

        async with runtime.connect() as conn:
            assert await conn.scalar(text("SELECT current_user")) == "easehr_runtime"

            assert not await conn.scalar(
                text("""
                    SELECT has_table_privilege(
                        current_user,
                        'public.users',
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                    )
                """)
            )

            with pytest.raises(DBAPIError) as denied:
                await conn.execute(text("SELECT email FROM public.users"))

            assert denied.value.orig.sqlstate == "42501"

    finally:
        await runtime.dispose()
        await owner.dispose()
