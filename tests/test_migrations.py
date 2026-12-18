import asyncio
import os
import secrets
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from easehr.core.config import MailerSettings, MigrationSettings, Settings
from easehr.database.session import (
    create_database_engine,
    create_session_factory,
)
from easehr.modules.authentication.delivery import deliver_verification
from easehr.modules.authentication.email_verification import (
    consume_verification,
    issue_verification,
)
from easehr.modules.authentication.passwords import (
    hash_password,
    verify_password,
)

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


def test_password_credentials(migrated_db, monkeypatch):
    """Verify password credential storage and access restrictions."""

    monkeypatch.setenv(
        "EASEHR_DB_PASSWORD",
        os.environ["EASEHR_TEST_RUNTIME_PASSWORD"],
    )

    asyncio.run(check_credentials())


async def check_credentials():
    password = SecretStr(secrets.token_urlsafe(24))

    encoded = (await hash_password(password)).get_secret_value()

    owner = create_database_engine(MigrationSettings().database_url)

    runtime = create_database_engine(Settings().database_url)

    try:
        async with owner.connect() as conn:
            assert await conn.scalar(
                text("""
                    SELECT
                        relrowsecurity
                        AND pg_get_userbyid(relowner) = 'easehr_migrator'
                    FROM pg_class
                    WHERE oid = 'public.password_credentials'::regclass
                """)
            )

            user_id = await conn.scalar(
                text("""
                    INSERT INTO public.users (email)
                    VALUES ('test@example.com') RETURNING id
                """)
            )

            insert = text("""
                INSERT INTO public.password_credentials (
                    user_id,
                    password_hash
                )
                VALUES (:uid, :encoded)
                RETURNING password_hash
            """)

            saved = await conn.scalar(
                insert,
                {
                    "uid": user_id,
                    "encoded": encoded,
                },
            )

            assert await verify_password(
                password,
                SecretStr(saved),
            )

            for uid, value, code in [
                (user_id, encoded, "23505"),
                (uuid4(), encoded, "23503"),
                (uuid4(), "invalid", "23514"),
            ]:
                with pytest.raises(IntegrityError) as error:
                    async with conn.begin_nested():
                        await conn.execute(
                            insert,
                            {
                                "uid": uid,
                                "encoded": value,
                            },
                        )

                assert error.value.orig.sqlstate == code

            await conn.rollback()

        async with runtime.connect() as conn:
            assert await conn.scalar(text("SELECT current_user")) == "easehr_runtime"

            assert not await conn.scalar(
                text("""
                    SELECT has_table_privilege(
                        current_user,
                        'public.password_credentials',
                        'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
                    )
                """)
            )

            with pytest.raises(DBAPIError) as denied:
                await conn.execute(
                    text("SELECT password_hash FROM public.password_credentials")
                )

            assert denied.value.orig.sqlstate == "42501"

    finally:
        await runtime.dispose()
        await owner.dispose()


@pytest.mark.parametrize(
    "case",
    [
        "race",
        "resend",
        "expired",
        "email",
        "disabled",
        "rollback",
        "access",
        "delivery",
        "failure",
    ],
)
def test_email_verification(migrated_db, monkeypatch, case):
    """Verify email token security using isolated PostgreSQL."""

    monkeypatch.setenv(
        "EASEHR_DB_PASSWORD",
        os.environ["EASEHR_TEST_RUNTIME_PASSWORD"],
    )

    monkeypatch.setenv(
        "EASEHR_MAILER_PASSWORD",
        os.environ["EASEHR_TEST_MAILER_PASSWORD"],
    )

    asyncio.run(check_verification(case))


async def check_verification(case):
    owner = create_database_engine(MigrationSettings().database_url)

    runtime = create_database_engine(Settings().database_url)

    mailer = create_database_engine(MailerSettings().database_url)

    worker = create_session_factory(mailer)
    admin = create_session_factory(owner)
    app = create_session_factory(runtime)

    email = f"{uuid4().hex}@example.com"

    async def issue():
        async with worker.begin() as session:
            return await issue_verification(session, uid)

    async def redeem(token):
        async with app.begin() as session:
            return await consume_verification(session, token)

    try:
        async with admin.begin() as session:
            uid = await session.scalar(
                text("INSERT INTO public.users(email) VALUES (:e) RETURNING id"),
                {"e": email},
            )

        if case == "failure":

            async def unavailable(message):
                raise TimeoutError("Transport unavailable")

            with pytest.raises(TimeoutError):
                await deliver_verification(
                    worker,
                    uid,
                    unavailable,
                )

            assert await issue() is None

            return

        if case == "delivery":
            sent = []

            async def capture(message):
                assert message.recipient == email

                assert await redeem(message.token)

                sent.append(message.recipient)

            assert await deliver_verification(
                worker,
                uid,
                capture,
            )

            assert not await deliver_verification(
                worker,
                uid,
                capture,
            )

            assert sent == [email]

            return

        # Concurrent issuance must produce only one token.
        attempts = await asyncio.gather(
            issue(),
            issue(),
        )

        assert attempts.count(None) == 1

        mail = next(item for item in attempts if item is not None)

        assert mail.recipient == email

        # Immediate resending must be blocked.
        assert await issue() is None

        token = mail.token

        key = {"uid": uid}

        # Verify that only a digest was stored.
        async with admin.begin() as session:
            digest = await session.scalar(
                text(
                    "SELECT token_hash FROM public.email_verifications "
                    "WHERE user_id=:uid"
                ),
                key,
            )

            assert digest == sha256(token.get_secret_value().encode("ascii")).digest()

        if case == "access":
            async with worker.begin() as session:
                assert (
                    await session.scalar(text("SELECT current_user")) == "easehr_mailer"
                )

                assert await session.scalar(
                    text("""
                        SELECT NOT (
                            rolsuper
                            OR rolcreatedb
                            OR rolcreaterole
                            OR rolbypassrls
                            OR rolreplication
                            OR has_schema_privilege('public', 'CREATE')
                        )
                        FROM pg_roles
                        WHERE rolname = current_user
                    """)
                )

                for table in (
                    "users",
                    "organisations",
                    "password_credentials",
                    "email_verifications",
                ):
                    assert not await session.scalar(
                        text("""
                            SELECT has_table_privilege(
                                current_user,
                                CAST(:name AS text),
                                'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'
                            )
                        """),
                        {
                            "name": f"public.{table}",
                        },
                    )

            with pytest.raises(DBAPIError) as refused:
                async with worker.begin() as session:
                    await consume_verification(
                        session,
                        token,
                    )

            assert refused.value.orig.sqlstate == "42501"
            async with app.begin() as session:
                assert await session.scalar(
                    text("""
                        SELECT
                            relrowsecurity
                            AND NOT has_table_privilege(
                                current_user,
                                oid,
                                'SELECT, INSERT, UPDATE, DELETE'
                            )
                        FROM pg_class
                        WHERE oid='public.email_verifications'::regclass
                    """)
                )

            with pytest.raises(DBAPIError) as denied:
                async with app.begin() as session:
                    await issue_verification(session, uid)

            assert denied.value.orig.sqlstate == "42501"

            return

        if case in ("resend", "expired"):
            age = timedelta(minutes=31 if case == "expired" else 2)

            async with admin.begin() as session:
                await session.execute(
                    text("""
                        UPDATE public.email_verifications
                        SET
                            issued_at = issued_at - CAST(:age AS interval),
                            expires_at = expires_at - CAST(:age AS interval)
                        WHERE user_id = :uid
                    """),
                    {
                        **key,
                        "age": age,
                    },
                )

            if case == "expired":
                assert not await redeem(token)
                return

            newer = await issue()

            assert newer is not None

            # The original unexpired token must now fail.
            assert not await redeem(token)

            token = newer.token

        if case in ("email", "disabled"):
            async with admin.begin() as session:
                change = (
                    "UPDATE public.users SET email=:e WHERE id=:uid"
                    if case == "email"
                    else "UPDATE public.users SET disabled_at=now() WHERE id=:uid"
                )

                await session.execute(
                    text(change),
                    {
                        **key,
                        "e": f"x{email}",
                    },
                )

                await session.execute(
                    text(
                        "UPDATE public.users SET email=:e, disabled_at=NULL "
                        "WHERE id=:uid"
                    ),
                    {
                        **key,
                        "e": email,
                    },
                )

            assert not await redeem(token)

            return

        if case == "rollback":
            async with app() as session:
                assert await consume_verification(
                    session,
                    token,
                )

                await session.rollback()

        # An unrelated token must fail.
        assert not await redeem(SecretStr(secrets.token_hex(32)))

        # Only one concurrent verification may succeed.
        results = await asyncio.gather(
            redeem(token),
            redeem(token),
        )

        assert sorted(results) == [False, True]

        # A consumed token cannot be reused.
        assert not await redeem(token)

        # Verified users cannot receive another token.
        assert await issue() is None

        async with admin.begin() as session:
            assert await session.scalar(
                text(
                    "SELECT email_verified_at IS NOT NULL FROM public.users "
                    "WHERE id=:uid"
                ),
                key,
            )

            # Changing a verified email must reset verification.
            await session.execute(
                text("UPDATE public.users SET email=:e WHERE id=:uid"),
                {
                    **key,
                    "e": f"x{email}",
                },
            )

            assert await session.scalar(
                text(
                    "SELECT email_verified_at IS NULL FROM public.users WHERE id=:uid"
                ),
                key,
            )

    finally:
        await mailer.dispose()
        await runtime.dispose()
        await owner.dispose()
